# Andmekvaliteet

Dokument kirjeldab andmekvaliteedi kontrolle, lähteandmetes leitud probleeme ja
nende käsitlemist. Lühikokkuvõte on [README-s](../README.md#andmekvaliteet),
andmemudel failis [database.md](database.md).

## Sisukord

1. [Kontrollide ülevaade](#kontrollide-ülevaade)
2. [Failitaseme kontrollid](#failitaseme-kontrollid)
3. [Kirjetaseme kontrollid](#kirjetaseme-kontrollid)
4. [Lähteandmetes leitud probleemid](#lähteandmetes-leitud-probleemid)
5. [Duplikaatide eemaldamine](#duplikaatide-eemaldamine)
6. [Tulemus enne kuriteo registreerimist](#tulemus-enne-kuriteo-registreerimist)

## Kontrollide ülevaade

Andmekvaliteeti kontrollitakse neljal tasandil. Kõik leitud probleemid
salvestatakse tabelisse `ops.data_issue` (koos faili, rea numbri ja
probleemi klassiga) ning neid kasutatakse igakuise impordi aruandes.

| Tasand | Kus | Näited |
|---|---|---|
| Fail | Python, `file_checks.py`, `load_file.py` | päis, kodeering, tühi fail, juba imporditud fail, liiga palju vigaseid ridu, poolik kuu |
| Kirje | Python, `row_checks.py` | kohustuslikud väljad, kuupäevad, koordinaadid, LSOA, identifikaator, tundmatud väärtused |
| Ridade ühes andmestikus | SQL, `sql/transform/*.sql` | duplikaadid, vastuolud sama Crime ID-ga ridade vahel |
| Andmestike vahel | SQL, `reporting.data_quality_summary` | tulemus ilma kuriteota, tulemus enne kuritegu |


Probleemide klassid:

- `rejected`: rida ei jõua core'i; rea algväärtused on veerus `raw_row`;
- `warning`: rida jõuab core'i, kuid väärtus vajab tähelepanu;
- `info`: teadaolev omadus, nt asukoht väljaspool Londonit.

## Failitaseme kontrollid

| Kontroll | Käsitlus | Põhjendus |
|---|---|---|
| Fail on tühi, ainult päis või ei ole UTF-8 | fail -> `failed/` | Faili ei saa lugeda. |
| Päis ei vasta ühelegi andmestikule, veerg puudub või on üleliigne | fail -> `failed/` | Puuduv veerg tähendaks andmete kadu, lisaveerg muutunud lähteformaati. Veergude järjekord võib erineda. |
| Sama sisuga (MD5) fail on juba imporditud | jäetakse vahele, fail -> `processed/` | Fail on töödeldud, uut infot pole. |
| Üle 10% ridadest lükatakse tagasi | fail -> `failed/` | Nii palju vigu viitab vigasele failile, mitte üksikutele vigastele kirjetele. Piir: `ETL_MAX_REJECTED_SHARE`. |
| Kuu kohta on alla 50% senistest ridadest | fail -> `failed/` | Kuu andmed asendatakse tervikuna; poolik fail ei tohi kustutada terviklikku kuud. Piir: `ETL_MIN_MONTH_SHARE`. |

## Kirjetaseme kontrollid

| Kontroll | Tase | Põhjendus |
|---|---|---|
| Kohustuslik väli puudub (kuu, politsei, kuriteo liik; tulemuste Crime ID; läbiotsimise tüüp, aeg, tulemus) | rejected | Ilma nendeta ei saa rida analüüsis kasutada. |
| Vigane kuu, kuupäev või ajavöönd, tulevikukuupäev | rejected | Ilma ajaandmeteta pole võimalik analüüsi teha.|
| Vigane Crime ID | rejected | Crime ID on võti. |
| Koordinaat ei ole arv, on väljaspool Suurbritanniat või ainult üks koordinaat | rejected | Vigane asukoht. |
| Vigane LSOA kood või nimi, ainult kood või ainult nimi | rejected | Vigane asukoht. |
| Veergude arv ei klapi | rejected | Rida on katki. |
| Tõeväärtus ei ole `True`/`False` | rejected | Vigane väärtus. |
| Tundmatu kategooria (nt uus kuriteoliik) | warning | Uus väärtus ei ole viga, kuid tähendab muutust allikas; see lisatakse klassifikaatorisse. |
| Alati tühjas veerus (`Context`, `Policing operation`) on väärtus | warning | Veerg ei jõua core'i; väärtuse ilmumine tähendab, et andmed läheksid kaotsi. |
| Crime ID puudub, kuid liik ei ole antisotsiaalne käitumine | warning | Identifikaator puudub tavaliselt ainult antisotsiaalsel käitumisel. |
| Asukoht väljaspool Londonit | info | Kuriteo registreeris Londoni politsei, rida jäetakse alles. Teadaolev ja stabiilne omadus (~0,1% ridadest); järsk kasv viitaks teise piirkonna failile. |

Lähteandmetes ühtegi rida tagasi ei lükatud. Kontrollide toimimist näitavad
testid (`tests/test_checks.py`) ja README
[testistsenaariumid](../README.md#4-import-pipeline).

## Lähteandmetes leitud probleemid

| # | Probleem | Ulatus | Käsitlus | Põhjendus |
|---|---|---|---|---|
| 1 | Täpsed duplikaatread | kuriteod ID-ga: 27 951 rida; tulemused: 154 644 rida | eemaldatakse, iga eemaldatud rida logitakse (`info`) | Sama kirje mitu korda (vt [Duplikaatide eemaldamine](#duplikaatide-eemaldamine)). |
| 2 | Identsed read ilma identifikaatorita | antisotsiaalne käitumine: 322 061 rida; läbiotsimised: 11 765 rida | jäetakse alles | Tõenäoliselt eraldi juhtumid: asukoht on anonüümitud lähima punktini, kuritegude aeg kuu täpsusega, läbiotsimised võivad olla grupi kaupa. Kustutamine alahindaks juhtumite arvu. |
| 3 | Sama Crime ID mitmel real erineva viimase tulemusega | 64 933 ID-d | päris tulemus eelistatakse vahestaatusele (`Status update unavailable`, `Under investigation`, `Awaiting court outcome`, `Court result unavailable`); muidu faili esimene rida; iga konflikt `warning` | Ridade järjekord failis ei ole ajaline. Vahestaatused on täpselt need 4 kategooriat, mida tulemuste failis ei esine. |
| 4 | Sama Crime ID mitmel real erineva kuriteoliigiga | 18 588 kuritegu | kõik liigid säilivad (`core.crime_crime_type`), `info` | Kombinatsioonid on loogilised (poevargus + vägivald, narkootikumid + relv): üks juhtum, mitu süütegu. Ühe liigi valimine alahindaks kuriteoliikide esinemist. |
| 5 | Asukoht puudub (`No Location`) | 34 678 rida (33 408 kuritegu) | asukoht `NULL`, analüüsis piirkond `(teadmata)` | Kuritegu on toimunud, ainult asukoht on teadmata. |
| 6 | Asukoht väljaspool Londonit | 3 948 kuritegu, 279 omavalitsust (sh Wales) | jäetakse alles, `info`; piirkond on vastav omavalitsus | Kuriteo registreeris Londoni politsei. Enamik on vahetult Londoni piiri taga (Spelthorne 343, Epping Forest 284, Elmbridge 159): tõenäoliselt piiriäärsed juhtumid või anonüümimisel nihutatud asukohad. |
| 7 | Tänavanimi suurtähtedes (`STONE BUILDINGS` ja `Stone Buildings` samas punktis) | 31% ridadest | sama punkti kohta eelistatakse suure algustähega kirjapilti | Alles jäi 223 suurtähtedes nime (nt teenumbrid `A3`), millel muud kuju polnud. |
| 8 | Menetlustulemus, mille kuritegu andmetes pole | 30 046 tulemust (24 032 kuritegu) | jäetakse alles; välisvõtit kuriteole pole; `reporting.data_quality_summary` | 75% neist on andmete esimese 3 kuu tulemused: kuriteod on registreeritud enne 2014-06. |
| 9 | Menetlustulemus on dateeritud enne kuriteo registreerimist | 848 tulemust (832 kuritegu) | jäetakse core'i alles; analüüsis arvestatakse ainult registreerimise kuul või hiljem saadud tulemusi | Valesti sobitatud kohtulahendid (vt [Tulemus enne kuriteo registreerimist](#tulemus-enne-kuriteo-registreerimist)). |
| 10 | `Reported by` ja `Falls within` on kõigil ridadel võrdsed | kõik read | mõlemad säilivad | Metaandmete järgi on neil erinev tähendus (edastaja ja piirkond) ja tulevikus võivad need erineda. |
| 11 | Alati tühjad veerud (`Context`, `Policing operation`) | kõik read | core'i ei kanta, importija kontrollib, et need on tühjad | Metaandmed: *„Currently, for newly added CSVs, this is always empty.“* |
| 12 | Läbiotsimise eesmärk puudub | 86 467 läbiotsimist (29%) | eesmärk `NULL` | Väärtust ei saa tuletada. |
| 13 | Läbiotsimise asukoht puudub | 192 008 läbiotsimist (63%) | asukoht `NULL` | Väärtust ei saa tuletada. Ükski analüüsiküsimus ei kasuta läbiotsimise asukohta. |
| 14 | Metaandmete veerutüübid on ebausaldusväärsed (koordinaadid `sc:Text`) | kõik failid | tüübid tuletati andmete profileerimisel | Vt [database.md](database.md). |
| 15 | Allikas võib kuu andmeid parandada või sama kuu korduvalt saata | - | failis olevate kuude andmed asendatakse tervikuna; poolik kuu lükatakse tagasi | Parandused jõuavad core'i ja korduv import ei tekita duplikaate. |

## Duplikaatide eemaldamine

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
  seega pole tõenäoline, et need on mitme kahtlustatava tulemused;
- sama rida esineb 2 kuni 9 või enam korda (2 korda: 106 271 rida, 3 korda:
  16 184, 4 korda: 3 341);
- süüdistuse ja kohtulahendite duplikaatide osakaal on sama suur või väiksem
  (`Suspect charged` 7,7%, `Offender sent to prison` 3,4%). Väike osa neist võib
  olla päris mitme kohtualusega kohtuasi, kuid neid ei saa eristada.

**Andmed ei kao.** Iga eemaldatud rida on tabelis `ops.data_issue` (kood
`duplicate_row`, faili ja rea numbriga), seega saab iga tulemuse esinemiste arvu
taastada.

**Kaalutud alternatiivid.** (1) Kõik read core'i (asendusvõti +
järjekorranumber): võimalik andmevigade kandmine andmebaasi,
(2) Üks rida koos koopiate arvuga (`source_rows`): info on juba olemas
`ops.data_issue` tabelis. Kumbki ei muudaks analüüsi vastuseid.

## Tulemus enne kuriteo registreerimist

848 menetlustulemust (832 kuritegu, 0,06% tulemusega kuritegudest) on dateeritud
1 kuni 13 kuud enne kuriteo registreerimist. Uuriti, mis on põhjus.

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
- Kuritegude failis on nende viimane tulemus `Court result unavailable` 93,7%
  juhtudest; tavaliselt 19,4%. Allikas ise ei loe varast kohtulahendit selle
  kuriteo tulemuseks.

**Lahendus.** Tulemused jäävad core'i alles: see on allika andmestik ja
`reporting.data_quality_summary` näitab nende arvu. Analüüsis
(`reporting.time_to_first_outcome`) arvestatakse ainult registreerimise kuul
või hiljem saadud tulemusi.
