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

**Kõik andmed korraga** (originaalfailid, ~5 mln rida, umbes 15 minutit):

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
| `reporting.import_monthly_summary` | kuu kokkuvõte: käivitused, failid, read, lisatud ja asendatud read, hoiatused |
| `reporting.import_file_summary` | iga fail: staatus, andmete kuud, read, lisatud, asendatud, vahele jäetud, tagasi lükatud, kestus |
| `reporting.import_issue_summary` | kvaliteediprobleemid kuu, andmestiku, koodi ja raskusastme kaupa |
| `reporting.import_errors` | ebaõnnestunud failid ja katkenud käivitused |
| `reporting.core_volume_by_month` | andmemaht core'is andmete kuu kaupa (puuduvate kuude tuvastamiseks) |
| `reporting.data_quality_summary` | andmestike vahelised kontrollid (nt tulemus ilma kuriteota, tulemus enne kuritegu; vt [data_quality.md](docs/data_quality.md)) |

Üksikasjad on tabelites `ops.import_run` (käivitused), `ops.import_file` (failid)
ja `ops.data_issue` (probleemid koos rea numbritega).

### 6. Analüüsipäringud

Viis küsimust on vaadetena `reporting` skeemis (`sql/init/06_reporting_analysis.sql`):

| Küsimus | Vaade |
|---|---|
| 1. Kuriteod kuude, piirkondade ja liikide lõikes | `reporting.crime_by_month_area_type` |
| 2. Muutus võrreldes eelmise aasta sama kuuga | `reporting.crime_yoy_by_month`, `reporting.crime_yoy_by_month_type` |
| 3. Süüdistuseni jõudnud identifikaatoriga kuritegude osakaal | `reporting.charge_rate_by_crime_type`, `reporting.charge_rate_by_month` |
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
  of another case`.
- **Aeg esimese tulemuseni** on kuudes, sest andmed on kuu täpsusega. Arvesse
  lähevad ainult registreerimise kuul või hiljem saadud tulemused; varasemad on
  valesti sobitatud kohtulahendid (vt [Tulemus enne kuriteo registreerimist](docs/data_quality.md#tulemus-enne-kuriteo-registreerimist)).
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
[`docs/london-police-records-metadata.json`](docs/london-police-records-metadata.json).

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
salvestatakse tabelisse `ops.data_issue` (koos faili, rea numbri ja
raskusastmega) ning need on igakuises impordi aruandes.

| Tasand | Kus | Näited |
|---|---|---|
| Fail | Python, `file_checks.py`, `load_file.py` | päis, kodeering, tühi fail, juba imporditud fail, üle 10% vigaseid ridu, poolik kuu |
| Kirje | Python, `row_checks.py` | kohustuslikud väljad, kuupäevad, koordinaadid, LSOA, identifikaator, tundmatud väärtused |
| Ridade vahel | SQL, `sql/transform/*.sql` | duplikaadid, vastuolud sama Crime ID ridade vahel |
| Andmestike vahel | SQL, `reporting.data_quality_summary` | tulemus ilma kuriteota, tulemus enne kuritegu |

Raskusastmed: `rejected` (rida ei jõua core'i), `warning` (rida jõuab core'i,
väärtus vajab tähelepanu), `info` (teadaolev omadus, nt eemaldatud duplikaat).

Lähteandmetes ühtegi rida tagasi ei lükatud, kuid leiti 15 probleemi.
Olulisemad otsused:

- **Duplikaadid** eemaldatakse ainult seal, kus identifikaator näitab, et tegu
  on sama kirjega (kuriteod Crime ID-ga, menetlustulemused). Identsed read ilma
  identifikaatorita jäetakse alles, sest aeg on kuu täpsusega ja asukoht
  anonüümitud.
- **Sama Crime ID mitmel real:** viimase tulemusena eelistatakse päris tulemust
  vahestaatusele; kõik kuriteoliigid säilivad (`core.crime_crime_type`).
- **Tulemus enne kuriteo registreerimist** (848 tulemust) on valesti sobitatud
  kohtulahend; küsimuses 4 seda ei arvestata.
- **Korduv import** asendab failis olevate kuude andmed; poolik kuu lükatakse
  tagasi.

Kontrollide tabelid, kõik leitud probleemid ja otsuste põhjendused:
**[docs/data_quality.md](docs/data_quality.md)**.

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
└── docs/
    ├── database.md          andmemudel (staging, core, ops)
    ├── data_quality.md      andmekvaliteedi kontrollid, leitud probleemid ja otsused
    └── london-police-records-metadata.json   lähteandmete metaandmed (Kaggle)
```

## Tehnilised valikud

| Valik | Põhjendus |
|---|---|
| **Python + SQL, ilma dbt ja Airflow'ta** | Ülesanne nõuab impordi, kvaliteedikontrolli ja automatiseerimise tegemist Pythonis. dbt katab ainult transformatsioonid ning Airflow oleks ühe igakuise töö jaoks liiga raske. Kui lahendus kasvaks (rohkem allikaid, mudeleid, meeskond), tasuks need üle vaadata. |
| **Docker Compose** | Lahendus peab olema korratavalt käivitatav. Konteinerid tagavad sama PostgreSQL-i ja Pythoni versiooni igas masinas ning ajastus liigub koos lahendusega. |
| **Kuupõhised failid** | Vastab päris allika avaldamisviisile ning võimaldab testida uute andmete saabumist, korduvat importi ja vigaseid faile. |
| **Baidipõhine jagamine** | Jagamine ei tohi andmeid muuta, et kõik kvaliteediprobleemid jõuaksid importijani ja oleksid seal käsitletavad. |
| **Staging + core + reporting** | Staging hoiab CSV ridu muutmata kujul, core on puhastatud relatsiooniline mudel, reporting sisaldab tõlgendusi (vaated). Eraldi vahekihti pole vaja, sest andmestikke on kolm. Andmemudel: [docs/database.md](docs/database.md). |
| **Kirjekontroll Pythonis, ridadevahelised kontrollid SQL-is** | Iga rida kontrollitakse Pythonis faili lugemise ajal (ülesande nõue). Duplikaadid ja vastuolud on mitme rea omadus ning SQL teeb need hulgana kiiremini. Kontrollid: [docs/data_quality.md](docs/data_quality.md). |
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
  ridu. Oluliselt väiksem kuu lükatakse tagasi (vt [Failitaseme kontrollid](docs/data_quality.md#failitaseme-kontrollid)).
- Kolme originaalfaili täislaadimine võtab umbes 15 minutit (peamiselt
  välisvõtmete kontroll 2 mln kuriteo korral). Kuufail imporditakse sekunditega.
- Kui andmebaas ei ole kättesaadav, ei saa käivitust andmebaasi salvestada. Viga
  on ajastaja logis (`docker compose logs app`) ja import proovitakse uuesti.
- Küsimuse 4 päring võtab täisandmetel ~30 s. Dashboardi jaoks tasuks
  analüüsivaated muuta materialiseeritud vaadeteks.

## AI kasutamine

Kirjeldatud eraldi dokumendis (lisatakse töö lõpus).
