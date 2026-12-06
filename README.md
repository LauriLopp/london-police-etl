# Londoni politseiandmete ETL

SMIT-i andmeinseneri kodutöö. Lahendus impordib Londoni politsei avaandmed
(registreeritud kuriteod, menetlustulemused, läbiotsimised) PostgreSQL-i
andmebaasi, kontrollib andmekvaliteeti, impordib uusi andmeid igakuiselt
automaatselt ning valmistab andmed analüüsiks ette.

> **Seis:** töö käib. Valmis on Dockeri keskkond, andmebaasi struktuur
> (staging, core, ops), import koos faili- ja kirjetaseme kontrollidega,
> staging -> core transform, igakuine ajastatud import, impordi aruandlus ja
> analüüsivaated.

## Sisukord

1. [Lahenduse ülevaade](#lahenduse-ülevaade)
2. [Paigaldamine ja käivitamine](#paigaldamine-ja-käivitamine)
3. [Andmed](#andmed)
4. [Andmekvaliteet](#andmekvaliteet)
5. [Projekti struktuur](#projekti-struktuur)
6. [Tehnilised valikud](#tehnilised-valikud)
7. [Teadaolevad piirangud](#teadaolevad-piirangud)
8. [AI kasutamine](#ai-kasutamine)

## Lahenduse ülevaade

Lahendus koosneb kahest Dockeri konteinerist:

| Teenus | Roll |
|---|---|
| `db` | PostgreSQL 17. Esimesel käivitusel loob `sql/init/` skriptid skeemid ja tabelid. |
| `app` | Python 3.12. Impordib andmed, kontrollib kvaliteeti, käivitab igakuise impordi. |

Andmevoog:

```
data/upcoming/    kuupõhised failid, mis "pole veel saabunud"
      │  (failide vabastamine)
data/incoming/    importija postkast: ainult seda kausta loetakse
      │
      ▼
failitaseme kontrollid ─► staging.* ─► kirjetaseme kontrollid ─► core.* ─► reporting.*
                               │                │
                               └──── ops.* (impordi logi, tagasilükatud read)
```

### Andmebaasi kihid

| Skeem | Sisu |
|---|---|
| `staging` | CSV read muutmata kujul, kõik veerud tekstina. Hoitakse ainult jooksva impordi ajal. |
| `core` | Tüübitud, valideeritud ja dubleerimata tabelid koos võtmetega. |
| `reporting` | Vaated analüüsiküsimustele vastamiseks. |
| `ops` | Impordi käivitused, tagasilükatud read ja andmekvaliteedi probleemid. |

Ülesehitus vastab medallion-arhitektuurile: `staging` ≈ bronze, `core` ≈ silver ja
gold, `reporting` ≈ analüüsikiht. Eraldi silver-kihti ei ole, sest kolme tabeli
puhul ei anna see lisaväärtust.

## Paigaldamine ja käivitamine

### Eeldused

- Docker koos Docker Compose'iga (Windowsis Docker Desktop koos WSL 2 integratsiooniga)
- Lähteandmed: [London Police Records (Kaggle)](https://www.kaggle.com/datasets/sohier/london-police-records)

### 1. Lähteandmed

Paki arhiiv lahti nii, et failid oleksid järgmises asukohas:

```
data/source/Police_records/london-street.csv
data/source/Police_records/london-outcomes.csv
data/source/Police_records/london-stop-and-search.csv
```

`data/` kaustastruktuur on versioonihalduses (`.gitkeep` failid), kuid andmefailid
mitte (kokku üle 1 GB).

### 2. Keskkonna käivitamine

```bash
cp .env.example .env        # vajadusel muuda paroole ja porti
docker compose up -d --build
```

Andmebaas on kättesaadav aadressil `localhost:5432` (vaikimisi andmebaas `police`,
kasutaja `etl`, parool `etl`).

### 3. Andmete jagamine kuupõhisteks failideks

```bash
docker compose run --rm app python scripts/split_demo_data.py
```

Skript loob kausta `data/upcoming/` iga andmestiku iga kuu kohta eraldi faili
ning kattuvate kuude testfailid (vt [Andmed](#andmed)). Kestus on umbes 1 minut.

### 4. Import (pipeline)

`app` konteineri põhiprotsess on ajastaja (`etl.scheduler`). See käivitab impordi
konteineri käivitumisel ja seejärel iga kuu 1. päeval kell 06:00 UTC. Iga
käivitus:

1. leiab kaustast `data/incoming/` uued CSV failid (andmestik tuvastatakse päise järgi);
2. impordib iga faili eraldi transaktsioonis: failikontroll -> staging -> kirjekontroll -> core;
3. liigutab faili kausta `data/processed/` (õnnestus või juba imporditud) või
   `data/failed/` (vigane fail).

Kui andmebaas pole kättesaadav, jäävad failid `incoming/` kausta ja import
proovib uuesti 5 minuti pärast. Ajastaja logi: `docker compose logs -f app`.

**Uue kuu saabumise simuleerimine:**

```bash
docker compose exec app python scripts/release_month.py 2014-06   # upcoming/ -> incoming/
docker compose exec app python -m etl.run_import                  # käivita kohe, ära oota kuu algust
```

Ilma teise käsuta impordib ajastaja failid järgmisel ajastatud käivitusel.
Demo jaoks saab ajastuse lühendada: `ETL_INTERVAL_SECONDS=30 docker compose up -d app`.

**Kõik andmed korraga** (originaalfailid, ~5 mln rida, umbes 13 minutit):

```bash
cp data/source/Police_records/*.csv data/incoming/
docker compose exec app python -m etl.run_import
```

**Testistsenaariumid:**

| Stsenaarium | Käsk | Oodatav tulemus |
|---|---|---|
| Uus kuu | `release_month.py 2014-07` + `run_import` | failid `processed/` kaustas, andmed core'is |
| Sama fail uuesti | `release_month.py 2014-07` + `run_import` | "vahele jäetud" (sama MD5), core ei muutu |
| Kattuvad kuud | `release_month.py --overlap` + `run_import` | mõlema kuu andmed asendatakse; kuude ridade arv on sama mis kuufailidest |
| Parandatud kuu | muuda kuufaili ridu ja kopeeri see `incoming/` kausta | kuu andmed asendatakse parandatud failiga |
| Poolik kuu | `head -1001 data/upcoming/street_2014-07.csv > data/incoming/x.csv` | fail `failed/` kaustas (`month_shrunk`), kuu jääb puutumata |
| Vigane fail | `echo "foo,bar" > data/incoming/x.csv` + `run_import` | fail `failed/` kaustas, põhjus `ops.data_issue` tabelis |
| Andmebaas maas | `docker compose stop db`, oota, `docker compose start db` | ajastaja proovib uuesti, failid imporditakse |

### 5. Impordi aruanne

Igakuine ülevaade impordi tulemustest: käivitused, failid, imporditud andmete
maht, andmekvaliteedi probleemid ja vead.

```bash
docker compose exec app python -m etl.report            # jooksev kuu
docker compose exec app python -m etl.report 2026-12    # valitud kuu
```

Ajastaja salvestab jooksva kuu aruande pärast iga käivitust faili
`data/reports/import_report_YYYY-MM.md`.

Aruanne põhineb `reporting` skeemi vaadetel, mida saab ka otse pärida:

| Vaade | Sisu |
|---|---|
| `reporting.import_monthly_summary` | kuu kokkuvõte: käivitused, failid, read, lisatud read, hoiatused |
| `reporting.import_file_summary` | iga fail: staatus, andmete kuud, read, lisatud, juba olemas, tagasi lükatud, kestus |
| `reporting.import_issue_summary` | kvaliteediprobleemid kuu, andmestiku, koodi ja raskusastme kaupa |
| `reporting.import_errors` | ebaõnnestunud failid ja katkenud käivitused |
| `reporting.core_volume_by_month` | andmemaht core'is andmete kuu kaupa (puuduvate kuude tuvastamiseks) |
| `reporting.data_quality_summary` | andmestike vahelised kontrollid (nt tulemus ilma kuriteota, tulemus enne kuritegu) |

Üksikasjad on tabelites `ops.import_run` (käivitused), `ops.import_file` (failid)
ja `ops.data_issue` (probleemid koos rea numbritega).

### 6. Analüüsipäringud

Viis küsimust on vaadetena `reporting` skeemis (`sql/init/06_reporting_analysis.sql`):

| Küsimus | Vaade |
|---|---|
| 1. Kuriteod kuude, piirkondade ja liikide lõikes | `reporting.crime_by_month_area_type` |
| 2. Muutus võrreldes eelmise aasta sama kuuga | `reporting.crime_yoy_by_month`, `reporting.crime_yoy_by_month_type` |
| 3. Süüdistuseni jõudnud identifikaatoriga kuritegude osakaal | `reporting.charge_rate_by_crime_type`, `reporting.charge_rate_by_month` (süüdistatud kuriteod: `reporting.crime_charged`) |
| 4. Keskmine aeg registreerimisest esimese menetlustulemuseni | `reporting.time_to_first_outcome` |
| 5. Vahistamisega lõppenud läbiotsimiste osakaal eesmärgi järgi | `reporting.search_arrest_rate_by_object` |

Näited:

```sql
-- 1. Westminsteri vargused 2016. aastal
SELECT * FROM reporting.crime_by_month_area_type
WHERE area = 'Westminster' AND crime_type = 'Other theft' AND month >= '2016-01-01' AND month < '2017-01-01'
ORDER BY month;

-- 2. Kõik kuud koos muutusega
SELECT * FROM reporting.crime_yoy_by_month ORDER BY month;

-- 3.–5. Kokkuvõte ja liigid
SELECT * FROM reporting.charge_rate_by_crime_type ORDER BY identified_crimes DESC;
SELECT * FROM reporting.time_to_first_outcome ORDER BY crimes_with_outcome DESC;
SELECT * FROM reporting.search_arrest_rate_by_object ORDER BY searches DESC;
```

Tõlgendused:

- **Piirkond** on omavalitsus (Londonis linnaosa), mis tuletatakse LSOA nimest.
  Asukohata kuriteod on piirkonnas `(teadmata)`.
- **Mitme liigiga kuritegu** loetakse iga liigi all. Kuritegude koguarv on vaates
  `crime_yoy_by_month`.
- **Süüdistus** tähendab tulemust `Suspect charged` või `Suspect charged as part
  of another case` või kohtulahendit (nt `Offender sent to prison`), mis on
  saadud registreerimise kuul või hiljem, sest kohtusse jõuab ainult
  süüdistusega kuritegu. Süüdistatud kuriteod on vaates `reporting.crime_charged`.
  Kohtulahendi reegel ei muuda praegu tulemust (vt [Andmekvaliteet](#lähteandmetes-leitud-probleemid), probleem 10).
- **Aeg esimese tulemuseni** on kuudes, sest andmed on kuu täpsusega. Arvesse
  lähevad ainult registreerimise kuul või hiljem saadud tulemused; varasemad on
  valesti sobitatud kohtulahendid (vt [Andmekvaliteet](#tulemus-enne-kuriteo-registreerimist)).
- **Vahistamine** tähendab tulemust `Suspect arrested`, **eesmärk** on `Object of search`.
- Viimaste kuude kuritegude menetlus võib veel kesta, mistõttu on nende
  süüdistuste osakaal madalam ja aeg tulemuseni lühem.

### Testid

```bash
docker compose exec app pytest
```

### Andmebaasi lähtestamine

```bash
docker compose down -v      # kustutab ka andmebaasi andmemahu
docker compose up -d
```

## Andmed

### Lähteandmed

Kolm CSV-faili Kaggle'i andmestikust "London Police Records" (Home Office'i
andmed, perioodi 2014–2017 hetktõmmis). Metaandmed asuvad failis
`docs/london-police-records-metadata.json`.

| Fail | Ridu | Periood | Sisu |
|---|---:|---|---|
| `london-street.csv` | 2 946 479 | 2014-06 … 2017-05 | Registreeritud kuriteod |
| `london-outcomes.csv` | 1 947 050 | 2014-06 … 2017-05 | Menetlustulemused |
| `london-stop-and-search.csv` | 302 623 | 2015-03 … 2017-04 | Isikute ja sõidukite läbiotsimised |

### Kuupõhised failid

Lähtefailid sisaldavad kõiki kuid korraga, kuid päris allikas (data.police.uk)
avaldab andmeid kuu kaupa. Igakuise impordi simuleerimiseks jagab
`scripts/split_demo_data.py` iga lähtefaili kuupõhisteks failideks:

```
data/upcoming/
├── street_2014-06.csv … street_2017-05.csv              (36 faili)
├── outcomes_2014-06.csv … outcomes_2017-05.csv          (36 faili)
├── stop_search_2015-03.csv … stop_search_2017-04.csv    (26 faili)
├── overlap/
│   ├── street_2014-07_2014-08.csv       kahe kuu fail korduva impordi testimiseks
│   ├── outcomes_2014-07_2014-08.csv
│   └── stop_search_2015-04_2015-05.csv
└── manifest.json                        ridade arv, kuud ja MD5 iga faili kohta
```

Kuu määratakse veerust `Month` (kuriteod ja menetlustulemused) või `Date`
(läbiotsimised). Read kopeeritakse baidi täpsusega, et jagamine ei muudaks
andmeid. Skript kontrollib lõpus, et väljundfailide ridade ja baitide summa
võrdub lähtefailiga ning et iga rea kuu vastab failinimele.

`overlap/` kausta failid sisaldavad kahte järjestikust kuud, millest üks on juba
imporditud. Nendega saab kontrollida, et korduv import ei tekita duplikaate.

## Andmekvaliteet

Andmekvaliteeti kontrollitakse neljal tasandil. Kõik leitud probleemid
salvestatakse tabelisse `ops.data_issue` (koos rea numbri ja raskusastmega) ning
need on igakuises impordi aruandes.

| Tasand | Kus | Näited |
|---|---|---|
| Fail | Python, `file_checks.py`, `load_file.py` | päis, kodeering, tühi fail, juba imporditud fail, liiga palju vigaseid ridu, poolik kuu |
| Kirje | Python, `row_checks.py` | kohustuslikud väljad, kuupäevad, koordinaadid, LSOA, identifikaator, tundmatud väärtused |
| Ridade vahel | SQL, `sql/transform/*.sql` | duplikaadid, vastuolud sama Crime ID ridade vahel |
| Andmestike vahel | SQL, `reporting.data_quality_summary` | tulemus ilma kuriteota, tulemus enne kuritegu |

Raskusastmed:

- `rejected`: rida ei jõua core'i;
- `warning`: rida jõuab core'i, kuid väärtus vajab tähelepanu;
- `info`: teadaolev omadus, nt eemaldatud duplikaat.

### Failitaseme kontrollid

| Kontroll | Käsitlus | Põhjendus |
|---|---|---|
| Fail on tühi, ainult päis või ei ole UTF-8 | fail -> `failed/` | Faili ei saa lugeda. |
| Päis ei vasta ühelegi andmestikule, veerg puudub või on üleliigne | fail -> `failed/` | Puuduv veerg tähendaks andmete kadu, lisaveerg muutunud lähteformaati. Veergude järjekord võib erineda. |
| Sama sisuga (MD5) fail on juba imporditud | vahele, fail -> `processed/` | Fail on töödeldud, uut infot pole. |
| Üle 10% ridadest lükatakse tagasi | fail -> `failed/` | Nii palju vigu viitab vigasele failile, mitte üksikutele vigastele kirjetele. Piir: `ETL_MAX_REJECTED_SHARE`. |
| Kuu kohta on alla 50% senistest ridadest | fail -> `failed/` | Kuu andmed asendatakse tervikuna; poolik fail ei tohi kustutada terviklikku kuud. Piir: `ETL_MIN_MONTH_SHARE`. |

### Kirjetaseme kontrollid

| Kontroll | Raskus | Põhjendus |
|---|---|---|
| Kohustuslik väli puudub (kuu, politsei, kuriteo liik; tulemuste Crime ID; läbiotsimise tüüp, aeg, tulemus) | rejected | Ilma nendeta ei saa rida analüüsis kasutada. |
| Vigane kuu, kuupäev või ajavöönd, tulevikukuupäev | rejected | Aeg on kõigi analüüside alus. |
| Vigane Crime ID (mitte 64 kuueteistkümnendmärki) | rejected | Crime ID on võti. |
| Koordinaat ei ole arv, on väljaspool Suurbritanniat või ainult üks koordinaat | rejected | Vigane asukoht. |
| Vigane LSOA kood või nimi, ainult kood või ainult nimi | rejected | Vigane asukoht. |
| Veergude arv ei klapi | rejected | Rida on katki. |
| Tõeväärtus ei ole `True`/`False` | rejected | Vigane väärtus. |
| Tundmatu kategooria (nt uus kuriteoliik) | warning | Uus väärtus ei ole viga, kuid tähendab muutust allikas; see lisatakse klassifikaatorisse. |
| Asukoht väljaspool Londonit | info | Kuriteo registreeris Londoni politsei, rida jäetakse alles. Teadaolev ja stabiilne omadus (~0,1% ridadest); järsk kasv viitaks teise piirkonna failile. |
| Alati tühjas veerus (`Context`, `Policing operation`) on väärtus | warning | Veerg ei jõua core'i; väärtuse ilmumine tähendab, et andmed läheksid kaotsi. |
| Crime ID puudub, kuid liik ei ole antisotsiaalne käitumine | warning | Identifikaator puudub tavaliselt ainult antisotsiaalsel käitumisel. |

Lähteandmetes ühtegi rida tagasi ei lükatud. Kontrollide toimimist näitavad
testid (`tests/test_checks.py`) ja README testistsenaariumid.

### Lähteandmetes leitud probleemid

Arvud on kolme lähtefaili täislaadimisest.

| # | Probleem | Ulatus | Käsitlus | Põhjendus | Staatus |
|---|---|---|---|---|---|
| 1 | Täpsed duplikaatread | kuriteod ID-ga: 27 951 rida; tulemused: 154 644 rida | eemaldatakse, iga eemaldatud rida logitakse (`info`) | Sama kirje mitu korda (vt [allpool](#duplikaatide-eemaldamine)). | otsustatud |
| 2 | Identsed read ilma identifikaatorita | antisotsiaalne käitumine: 322 061 rida; läbiotsimised: 11 765 rida | jäetakse alles | Tõenäoliselt eraldi juhtumid: asukoht on anonüümitud lähima punktini, kuritegude aeg kuu täpsusega, läbiotsimised võivad olla grupi kaupa. Kustutamine alahindaks juhtumite arvu. | otsustatud |
| 3 | Sama Crime ID mitmel real erineva viimase tulemusega | 64 933 ID-d | päris tulemus eelistatakse vahestaatusele (`Status update unavailable`, `Under investigation`, `Awaiting court outcome`, `Court result unavailable`); muidu faili esimene rida; iga konflikt `warning` | Ridade järjekord failis ei ole ajaline (esimene rida vastas tegelikule viimasele tulemusele 47%, viimane 36% juhtudest). Vahestaatused on täpselt need 4 kategooriat, mida tulemuste failis ei esine. | otsustatud |
| 4 | Sama Crime ID mitmel real erineva kuriteoliigiga | 18 588 kuritegu | kõik liigid säilivad (`core.crime_crime_type`), `info` | Kombinatsioonid on loogilised (poevargus + vägivald, narkootikumid + relv): üks juhtum, mitu süütegu. Ühe liigi valimine alahindaks osa liike kuni 6%. Liikide kaupa summeerides on summa 0,7% suurem kui kuritegude arv. | otsustatud |
| 5 | Asukoht puudub (`No Location`) | 34 678 rida (33 408 kuritegu) | asukoht `NULL`, analüüsis piirkond `(teadmata)` | Kuritegu on toimunud, ainult asukoht on teadmata. | otsustatud |
| 6 | Asukoht väljaspool Londonit | 3 948 kuritegu, 279 omavalitsust (sh Wales) | jäetakse alles, `info`; piirkond on vastav omavalitsus | Kuriteo registreeris Londoni politsei. Piirkond ei pea olema Londonis. Enamik on vahetult Londoni piiri taga (Spelthorne 343, Epping Forest 284, Elmbridge 159), tõenäoliselt piiriäärsed juhtumid või anonüümimisel nihutatud asukohad. | otsustatud |
| 7 | Tänavanimi suurtähtedes (`STONE BUILDINGS` ja `Stone Buildings` samas punktis) | 31% ridadest | sama punkti kohta eelistatakse tavalist kirjapilti | Üks punkt, üks nimi. Alles jäi 223 suurtähtedes nime (nt teenumbrid `A3`), millel muud kuju polnud. | otsustatud |
| 8 | Menetlustulemus, mille kuritegu andmetes pole | 30 046 tulemust (24 032 kuritegu) | jäetakse alles; välisvõtit kuriteole pole; `reporting.data_quality_summary` | 75% neist on andmete esimese 3 kuu tulemused: kuriteod on registreeritud enne 2014-06. | otsustatud |
| 9 | Menetlustulemus on dateeritud enne kuriteo registreerimist | 848 tulemust (832 kuritegu, 0,06% tulemusega kuritegudest), 1 kuni 13 kuud varem | küsimuses 4 arvestatakse ainult registreerimise kuul või hiljem saadud tulemusi; tulemused jäävad core'i alles | Varased tulemused on valesti sobitatud kohtulahendid (vt [allpool](#tulemus-enne-kuriteo-registreerimist)). Kõigil 832 kuriteol on ka hilisem tulemus, seega ükski kuritegu küsimusest 4 välja ei jää. | otsustatud |
| 10 | Süüdistuse tõlgendus (küsimus 3) | 2 273 kohtulahendiga kuritegu ilma süüdistuse tulemuseta | süüdistus = `Suspect charged`, `Suspect charged as part of another case` **või** kohtulahend registreerimise kuul või hiljem | Kohtusse jõuab ainult süüdistusega kuritegu. Kõik 2 273 süüdistuseta kohtulahendiga kuritegu on registreeritud enne andmete algust: neid kuritegude failis ei ole ja nende tulemused on andmete alguses (2014-06: 810, 2014-07: 384, 2014-08: 236 jne). Süüdistus esitati neile seega enne 2014-06. Kõigil 151 485 kuritegude failis oleval kohtulahendiga kuriteol on ka süüdistuse tulemus, seega lisab kohtulahendi reegel praegu 0 kuritegu ja vastus on 222 593 / 2 141 607 = 10,39%. Reegel tagab, et süüdistus ei jää arvestamata, kui tulevases failis süüdistuse rida puudub. | otsustatud |
| 11 | `Reported by` ja `Falls within` on kõigil ridadel võrdsed | kõik read | mõlemad säilivad | Metaandmete järgi on neil eri tähendus ja tulevikus võivad need erineda. | otsustatud |
| 12 | Alati tühjad veerud (`Context`, `Policing operation`) | kõik read | core'i ei kanta, importija kontrollib, et need on tühjad | Metaandmed: *„Currently, for newly added CSVs, this is always empty.“* | otsustatud |
| 13 | Läbiotsimise eesmärk puudub | 86 467 läbiotsimist (29%) | eesmärk `NULL`, küsimuses 5 rida `(teadmata)` | Väärtust ei saa tuletada. | otsustatud |
| 14 | Läbiotsimise asukoht puudub | 192 008 läbiotsimist (63%) | asukoht `NULL` | Väärtust ei saa tuletada. Ükski analüüsiküsimus ei kasuta läbiotsimise asukohta. | otsustatud |
| 15 | Metaandmete veerutüübid on ebausaldusväärsed (koordinaadid `sc:Text`) | kõik failid | tüübid tuletati andmete profileerimisel | Vt `docs/database.md`. | otsustatud |
| 16 | Allikas võib kuu andmeid parandada või sama kuu korduvalt saata | - | failis olevate kuude andmed asendatakse tervikuna; poolik kuu lükatakse tagasi | Parandused jõuavad core'i ja korduv import ei tekita duplikaate. | otsustatud |

### Duplikaatide eemaldamine

Andmed on kuu täpsusega ja asukohad on anonüümitud, seega võivad kaks eri
juhtumit näida identsed. Seetõttu eemaldatakse duplikaate ainult seal, kus
identifikaator näitab, et tegu on sama kirjega:

| Andmestik | Identsed read | Käsitlus | Põhjendus |
|---|---|---|---|
| Kuriteod Crime ID-ga | 27 951 | eemaldatakse | Crime ID on politsei kuriteo numbri räsi: üks ID = üks kuritegu. Kaks eri kuritegu samas kuus ja kohas oleksid eri ID-ga. |
| Kuriteod ilma ID-ta (antisotsiaalne käitumine) | 322 061 | jäetakse alles | Identifikaator puudub; eri juhtumid samas kuus ja anonüümitud punktis on identsed. |
| Läbiotsimised | 11 765 | jäetakse alles | Identifikaator puudub; täpse ajaga identsed read võivad olla grupi läbiotsimine. |
| Menetlustulemused | 154 644 | eemaldatakse | Vt allpool. |

**Menetlustulemused.** Võti on (kuritegu, kuu, tulemus). Teoreetiliselt võib
kaotsi minna kaks päris tulemust: nt kahele kahtlustatavale samas kuus esitatud
süüdistus annaks kaks identset rida, sest tulemuste failis isikut ei ole. Andmed
näitavad aga, et duplikaadid on valdavalt ekspordi viga:

- kõige rohkem duplikaate on tulemusel `Investigation complete; no suspect
  identified`: 124 462 rida (9,1% selle tulemuse ridadest). Kahtlustatavat pole,
  seega ei saa need olla mitme kahtlustatava tulemused;
- sama rida esineb 2 kuni 9 või enam korda (2 korda: 106 271 rida, 3 korda: 16 184, 4
  korda: 3 341);
- süüdistuse ja kohtulahendite duplikaatide osakaal on sama suur või väiksem
  (`Suspect charged` 7,7%, `Offender sent to prison` 3,4%). Väike osa neist võib
  olla päris mitme kohtualusega kohtuasi, kuid neid ei saa eristada.

**Mõju.** Analüüsiküsimusi see ei mõjuta: küsimus 3 kontrollib, *kas*
kuriteol on süüdistus, ja küsimus 4 kasutab *esimese* tulemuse kuud. Kaob ainult
tulemuste ridade arv, mida ükski küsimus ei kasuta.

**Andmed ei kao.** Iga eemaldatud rida on tabelis `ops.data_issue` (kood
`duplicate_row`, faili ja rea numbriga), seega saab iga tulemuse esinemiste arvu
taastada.

**Kaalutud alternatiivid.** (1) Kõik read core'i (asendusvõti +
järjekorranumber): tulemuste arvud oleksid ~8% suuremad ekspordi vigade võrra.
(2) Üks rida koos koopiate arvuga (`source_rows`): info on juba olemas
`ops.data_issue` tabelis. Kumbki ei muudaks analüüsi vastuseid.

### Tulemus enne kuriteo registreerimist

848 menetlustulemust on dateeritud 1 kuni 13 kuud enne kuriteo registreerimist.
Uuriti, mis on põhjus.

**Miks see juhtub.** Menetlustulemused tulevad kahest allikast:

- politsei toimingud (nt `Suspect charged`) tulevad otse politsei
  kuritegude registrist ja on kuriteoga seotud kuriteo numbri kaudu;
- kohtulahendid (nt `Offender sent to prison`) võtab justiitsministeerium
  politsei riiklikust andmebaasist (PNC). Ühist identifikaatorit kuriteo ja
  kohtuasja vahel ei ole, seega seotakse kohtulahend kuriteoga **ligikaudse
  sobitamise** teel. Sobitamisel on 36 tunnuste kombinatsiooni, millest osa ei
  kasuta kuriteo numbrit üldse, vaid nt kinnipidamise numbrit, süüteo koodi,
  kuupäeva ja postiindeksit ([MoJ, *Understanding the Justice Outcome Data*,
  2012](https://data.police.uk/about/#court-result-matching); data.police.uk
  järgi on sobitamise edukus 19–97%).

Kui sama isik on varem samas kohas sama süüteo eest süüdi mõistetud, võib tema
varasema kohtuasja tulemus sattuda uuele kuriteole.

**Mida andmed näitavad.**

- Kõik 848 varast tulemust on kohtulahendid; politsei toiminguid nende hulgas
  ei ole.
- 776 kuriteol 832-st on muster „kohtulahend -> `Suspect charged`
  registreerimise kuul“.
- Pärast süüdistust tuleb kohtulahend 2,1% neist kuritegudest; tavalistel
  süüdistusega kuritegudel 52,3%.
- Kuritegude failis on nende viimane tulemus `Court result unavailable` 93,7%
  juhtudest; tavaliselt 19,4%. Allikas ise ei loe varast kohtulahendit selle
  kuriteo tulemuseks.
- Ülekaalus on korduvrikkujatele tüüpilised liigid: narkootikumid 35% (kõigist
  tulemusega kuritegudest 7%), `Other crime` 20% (1,7%), relvad 5% (0,8%).

**Ümber lükatud seletused.**

- Failid ei ole teineteise suhtes nihkes: mõlemad katavad samad 36 kuud ja
  juhtumid jagunevad ühtlaselt kõigi kuude vahel. Nihe mõjutaks sadu tuhandeid
  ridu, mitte 0,06%.
- Kuu piir (tulemus kuu lõpus, registreerimine järgmise alguses) ei seleta kuni
  13-kuust vahet.
- Kuriteo uuesti registreerimist uue ID-ga ei kinnitanud: sama liigi varasem
  kuritegu samas kohas leidus 24% juhtudest, kontrollgrupis 37%.

**Käsitlus.** Tulemused jäävad core'i alles: see on allika andmestik ja
`reporting.data_quality_summary` näitab nende arvu. Küsimuses 4 arvestatakse
ainult registreerimise kuul või hiljem saadud tulemusi.

## Projekti struktuur

```
.
├── docker-compose.yml       db- ja app-teenus
├── Dockerfile               Pythoni rakenduse pilt
├── .env.example             keskkonnamuutujate näidis
├── requirements.txt
├── sql/
│   ├── init/                skeemid, tabelid ja aruandluse vaated (andmebaasi esimesel loomisel)
│   └── transform/           staging -> core, üks fail andmestiku kohta
├── src/etl/
│   ├── scheduler.py         ajastaja (app konteineri põhiprotsess)
│   ├── run_import.py        üks käivitus: incoming/ -> andmebaas -> processed/ või failed/
│   ├── load_file.py         ühe faili import: kontroll -> staging -> core
│   ├── report.py            igakuine impordi aruanne
│   ├── file_checks.py       failitaseme kontrollid
│   ├── row_checks.py        kirjetaseme kontrollid
│   ├── staging.py           CSV laadimine staging'usse
│   ├── transform.py         transformi SQL-i käivitamine
│   └── datasets.py          andmestike veerukirjeldused
├── tests/                   kontrollide testid
├── scripts/
│   ├── split_demo_data.py   lähteandmete jagamine kuupõhisteks failideks
│   └── release_month.py     kuu failide "saabumine": upcoming/ -> incoming/
├── data/                    andmed (versioonihalduses ainult kaustad, mitte failid)
│   ├── source/              originaalfailid, ei muudeta
│   ├── upcoming/            kuupõhised failid, mis ootavad "saabumist"
│   ├── incoming/            importija postkast
│   ├── processed/           edukalt imporditud failid
│   ├── failed/              failid, mida ei õnnestunud importida
│   └── reports/             igakuised impordi aruanded
└── docs/                    dokumentatsioon (sh database.md) ja lähteandmete metaandmed
```

## Tehnilised valikud

| Valik | Põhjendus |
|---|---|
| **Python + SQL, ilma dbt ja Airflow'ta** | Ülesanne nõuab impordi, kvaliteedikontrolli ja automatiseerimise tegemist Pythonis. dbt katab ainult transformatsioonid ning Airflow oleks ühe igakuise töö jaoks liiga raske. Kui lahendus kasvaks (rohkem allikaid, mudeleid, meeskond), tasuks need üle vaadata. |
| **Docker Compose** | Lahendus peab olema korratavalt käivitatav. Konteinerid tagavad sama PostgreSQL-i ja Pythoni versiooni igas masinas ning ajastus liigub koos lahendusega. |
| **Kuupõhised failid** | Vastab päris allika avaldamisviisile ning võimaldab testida uute andmete saabumist, korduvat importi ja vigaseid faile. |
| **Baidipõhine jagamine** | Jagamine ei tohi andmeid muuta, et kõik kvaliteediprobleemid jõuaksid importijani ja oleksid seal käsitletavad. |
| **Staging + core + reporting** | Staging hoiab CSV ridu muutmata kujul, core on puhastatud relatsiooniline mudel, reporting sisaldab tõlgendusi (vaated). Eraldi vahekihti pole vaja, sest andmestikke on kolm. Andmemudel: `docs/database.md`. |
| **Kirjekontroll Pythonis, ridadevahelised kontrollid SQL-is** | Iga rida kontrollitakse Pythonis faili lugemise ajal (ülesande nõue). Duplikaadid ja vastuolud on mitme rea omadus ning SQL teeb need hulgana kiiremini. |
| **Fail = transaktsioon** | Vea korral ei jää core'i poolikuid andmeid. |
| **Korduv import asendab kuu** | Allikas avaldab ja parandab andmeid kuu kaupa. Kuu asendamine tervikuna toob parandused kohale ega tekita duplikaate. |
| **Ajastaja Pythoni tsüklina, mitte cron** | Töötab konteineris ilma lisateenusteta, käivitab impordi ka konteineri käivitumisel ja proovib vea korral uuesti. |

## Teadaolevad piirangud

- Lähteandmed on 2017. aasta hetktõmmis. Igakuist importi demonstreeritakse
  kuupõhiste failidega, mitte päris andmeallikaga.
- Andmete jagamine eeldab, et CSV-väljad ei sisalda reavahetusi (lähteandmetes
  neid ei ole; vastasel juhul skript katkestab töö veateatega).
- Andmed on kuu täpsusega, seega on aeg esimese menetlustulemuseni (küsimus 4)
  kuudes ja 0 tähendab "samas kuus".
- Viimaste kuude kuritegude menetlus võib veel kesta: nende süüdistuste osakaal
  (küsimus 3) on madalam ja aeg tulemuseni lühem kui lõplikult.
- Kuu andmed asendatakse impordil tervikuna, seega peab fail sisaldama kuu kõiki
  ridu. Oluliselt väiksem kuu lükatakse tagasi (vt [Andmekvaliteet](#andmekvaliteet)).
- Kolme originaalfaili täislaadimine võtab umbes 13 minutit (peamiselt
  välisvõtmete kontroll 2 mln kuriteo korral). Kuufail imporditakse sekunditega.
- Kui andmebaas ei ole kättesaadav, ei saa käivitust andmebaasi salvestada. Viga
  on ajastaja logis (`docker compose logs app`) ja import proovitakse uuesti.
- Küsimuse 4 päring võtab täisandmetel ~30 s. Dashboardi jaoks tasuks
  analüüsivaated muuta materialiseeritud vaadeteks.

## AI kasutamine

Kirjeldatud eraldi dokumendis (lisatakse töö lõpus).
