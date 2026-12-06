# Andmebaasi struktuur

Dokument kirjeldab `staging` ja `core` skeemi. `reporting` (analüüsivaated) ja
`ops` (impordi logi, kvaliteediprobleemid) kirjeldatakse eraldi, kui importija on
valmis. Siin on `ops.import_file` näidatud ainult seetõttu, et kõik read viitavad
failile, millest nad pärinevad.

Andmevoog: `CSV ─► staging.* (tekst) ─► kontrollid ─► core.* (tüübitud, võtmetega)`

## Staging

Staging-tabelid on CSV-failide peegelpilt: iga lähteveerg on `text` tüüpi ja
ridu ei muudeta. Nii jõuab iga rida andmebaasi ka siis, kui selle väärtused on
vigased, ning kvaliteedikontroll toimub SQL-is ja Pythonis, mitte `COPY` käsus.
Tabelid tühjendatakse iga faili impordi alguses.

Lisaveerud:

- `import_file_id`: millisest failist rida pärineb;
- `source_line_no`: rea number failis. Selle järgi saab tagasilükatud rea failist üles leida.

```mermaid
erDiagram
    import_file ||--o{ street : "laeb"
    import_file ||--o{ outcomes : "laeb"
    import_file ||--o{ stop_search : "laeb"

    import_file {
        bigint import_file_id PK "ops skeem, kirjeldatakse hiljem"
        text file_name
        text file_md5
    }

    street {
        bigint import_file_id FK
        integer source_line_no
        text crime_id "Crime ID"
        text month "Month"
        text reported_by "Reported by"
        text falls_within "Falls within"
        text longitude "Longitude"
        text latitude "Latitude"
        text location "Location"
        text lsoa_code "LSOA code"
        text lsoa_name "LSOA name"
        text crime_type "Crime type"
        text last_outcome_category "Last outcome category"
        text context "Context"
    }

    outcomes {
        bigint import_file_id FK
        integer source_line_no
        text crime_id "Crime ID"
        text month "Month"
        text reported_by "Reported by"
        text falls_within "Falls within"
        text longitude "Longitude"
        text latitude "Latitude"
        text location "Location"
        text lsoa_code "LSOA code"
        text lsoa_name "LSOA name"
        text outcome_type "Outcome type"
    }

    stop_search {
        bigint import_file_id FK
        integer source_line_no
        text type "Type"
        text date "Date"
        text part_of_a_policing_operation "Part of a policing operation"
        text policing_operation "Policing operation"
        text latitude "Latitude"
        text longitude "Longitude"
        text gender "Gender"
        text age_range "Age range"
        text self_defined_ethnicity "Self-defined ethnicity"
        text officer_defined_ethnicity "Officer-defined ethnicity"
        text legislation "Legislation"
        text object_of_search "Object of search"
        text outcome "Outcome"
        text outcome_linked_to_object_of_search "Outcome linked to object of search"
        text removal_of_more_than_just_outer_clothing "Removal of more than just outer clothing"
    }
```

## Core

Core on puhastatud relatsiooniline mudel: kolm faktitabelit (`crime`, `outcome`,
`stop_search`), asukohatabelid (`location` → `lsoa` → `local_authority`) ja
väikesed klassifikaatorid. Core sisaldab ainult seda, mis on lähteandmetes või
neist üheselt tuletatav. Tõlgendused (nt millised tulemused loetakse
süüdistuseks või vahistamiseks) on `reporting` kihis.

`import_file` kuulub `ops` skeemi (vt [Ops](#ops)). Siin on see näidatud
välisvõtmete pärast.

```mermaid
erDiagram
    import_file      ||--o{ crime           : "esimene import"
    import_file      ||--o{ outcome         : "esimene import"
    import_file      ||--o{ stop_search     : "esimene import"
    police_force     ||--o{ crime           : "reported_by / falls_within"
    police_force     ||--o{ outcome         : "reported_by / falls_within"
    local_authority  ||--o{ lsoa            : "koosneb"
    lsoa             |o--o{ location        : "asub"
    location         |o--o{ crime           : "asukoht"
    location         |o--o{ stop_search     : "asukoht"
    crime            ||--|{ crime_crime_type : "liigid"
    crime_type       ||--o{ crime_crime_type : "liik"
    outcome_category |o--o{ crime           : "viimane tulemus"
    outcome_category ||--o{ outcome         : "tulemus"
    crime            |o..o{ outcome         : "crime_id (ilma FK-ta)"
    search_object    |o--o{ stop_search     : "eesmärk"
    search_outcome   ||--o{ stop_search     : "tulemus"

    import_file {
        bigint import_file_id PK "ops skeem, kirjeldatakse hiljem"
        text file_name
        text file_md5
    }

    police_force {
        smallint police_force_id PK
        text name UK "Metropolitan Police Service, City of London Police"
    }

    local_authority {
        smallint local_authority_id PK
        text name UK "nt Camden; LSOA nimest tuletatud"
    }

    lsoa {
        char lsoa_code PK "9 märki, nt E01000914"
        text lsoa_name "nt Camden 028B"
        smallint local_authority_id FK
    }

    location {
        integer location_id PK
        numeric latitude UK "numeric(9,6); UK koos longitude-ga"
        numeric longitude UK "numeric(9,6)"
        text location_name "nt On or near Stone Buildings; NULL lubatud"
        char lsoa_code FK "NULL lubatud"
    }

    crime_type {
        smallint crime_type_id PK
        text name UK "14 väärtust"
    }

    crime_crime_type {
        bigint crime_key PK,FK "liitvõti 1/2"
        smallint crime_type_id PK,FK "liitvõti 2/2"
    }

    outcome_category {
        smallint outcome_category_id PK
        text name UK "27 väärtust, ühine crime ja outcome tabelile"
    }

    search_object {
        smallint search_object_id PK
        text name UK "10 väärtust"
    }

    search_outcome {
        smallint search_outcome_id PK
        text name UK "8 väärtust"
    }

    crime {
        bigint crime_key PK "surrogaatvõti"
        text crime_id UK "64 märki; NULL antisotsiaalse käitumise korral"
        date month "kuu esimene päev, nt 2014-06-01"
        smallint reported_by_force_id FK
        smallint falls_within_force_id FK
        smallint crime_type_id FK
        smallint last_outcome_category_id FK "NULL lubatud"
        integer location_id FK "NULL, kui asukoht puudub"
        text row_hash UK "UK koos occurrence_no-ga"
        smallint occurrence_no UK "identse rea järjekorranumber kuus"
        bigint import_file_id FK
    }

    outcome {
        text crime_id PK "liitvõti 1/3"
        date month PK "liitvõti 2/3; kuu esimene päev"
        smallint outcome_category_id PK "liitvõti 3/3"
        smallint reported_by_force_id FK
        smallint falls_within_force_id FK
        bigint import_file_id FK
    }

    stop_search {
        bigint stop_search_key PK "surrogaatvõti"
        timestamptz searched_at "nt 2015-03-02 16:40:00+00"
        text search_type "Person / Vehicle / Person and Vehicle search"
        boolean part_of_policing_operation "NULL lubatud"
        integer location_id FK "NULL lubatud"
        text gender "NULL lubatud"
        text age_range "NULL lubatud"
        text self_defined_ethnicity "NULL lubatud"
        text officer_defined_ethnicity "NULL lubatud"
        text legislation
        smallint search_object_id FK "NULL lubatud"
        smallint search_outcome_id FK
        boolean outcome_linked_to_object "NULL lubatud"
        boolean removal_of_outer_clothing "NULL lubatud"
        text row_hash UK "UK koos occurrence_no-ga"
        smallint occurrence_no UK "identse rea järjekorranumber"
        bigint import_file_id FK
    }
```

## Ops

| Tabel | Sisu |
|---|---|
| `ops.import_file` | Iga imporditud või importida proovitud fail: MD5, andmestik, staatus (`running`, `success`, `failed`, `skipped`), ridade arv, tagasi lükatud read, failis olevad kuud, transformi sammude kaupa lisatud read (`stats`) ja veateade. Sama MD5-ga faili ei impordita teist korda edukalt. |
| `ops.data_issue` | Andmekvaliteedi probleemid. Kirjetaseme probleemil on `source_line_no` (rea number failis), failitaseme probleemil mitte. Raskusaste: `rejected` (rida ei jõua core'i), `warning` (rida jõuab core'i, väärtus vajab tähelepanu) või `info` (teadaolev omadus, nt eemaldatud duplikaat). Tagasi lükatud rea algväärtused on veerus `raw_row`. |

## Võtmed ja põhjendused

Otsused põhinevad lähteandmete profileerimisel (kõik kolm faili tervikuna).

| Tabel | Võti | Põhjendus |
|---|---|---|
| `crime` | `crime_key` (surrogaat) | 708 264 rida (24%) on antisotsiaalne käitumine ilma `Crime ID`-ta. Loomulik võti puudub just neil ridadel. |
| `crime` | `crime_id` UNIQUE (NULL lubatud) | Identifikaatoriga kuritegu on core'is üks rida. Postgres lubab UNIQUE veerus mitu NULL väärtust. |
| `crime`, `stop_search` | (`row_hash`, `occurrence_no`) UNIQUE | Korduva impordi võti ridadele, millel loomulik võti puudub. 322 061 identifikaatorita kuriteorida ja 11 765 läbiotsimist on mõne teise reaga täpselt identsed. Need on tõenäoliselt eraldi juhtumid, sest asukoht on anonüümitud lähima punktini ja kuritegude aeg on ainult kuu täpsusega. Seepärast neid ei kustutata. `occurrence_no` (1, 2, 3, …) eristab identseid ridu. Korduval impordil asendatakse kuu andmed tervikuna. |
| `crime_crime_type` | (`crime_key`, `crime_type_id`) | Vahetabel: 18 588 kuriteol on mitu liiki (nt poevargus + vägivald samas juhtumis). Ühe liigi valimiseks puudub alus ja see alahindaks osa liike kuni 6%. Liikide kaupa summeerides on summa 0,7% (19 150 võrra) suurem kui kuritegude arv, sest kuritegu kuulub mitmesse liiki. Kuritegude koguarv loetakse tabelist `crime`. |
| `outcome` | (`crime_id`, `month`, `outcome_category_id`) | Pärast 154 644 täpse duplikaadi eemaldamist on see kombinatsioon unikaalne. (`crime_id`, `month`) üksi ei ole unikaalne, sest kuriteol võib samas kuus olla mitu tulemust. |
| `outcome` → `crime` | välisvõtit ei ole | 24 032 tulemuse `crime_id` puudub kuritegude failis (tõenäoliselt enne 2014-06 registreeritud kuriteod). Välisvõti lükkaks need tagasi. Seos tehakse päringutes `crime_id` järgi ja seoseta read märgitakse kvaliteediprobleemiks. |
| `location` | `location_id` + (`latitude`, `longitude`) UNIQUE | 63 146 eri punkti. Iga punkti juurde kuulub andmetes alati sama tänavanimi (tähesuurust arvestamata) ja sama LSOA, seega sõltuvad need punktist, mitte kuriteost. 99% läbiotsimiste punktidest on samad punktid, nii saavad ka läbiotsimised LSOA ja omavalitsuse. |
| `lsoa` | `lsoa_code` (loomulik) | Kood on ametlik ja stabiilne. Kood → nimi on andmetes alati üheselt määratud (6910 koodi). |
| `local_authority` | `smallint` surrogaat + `name` UNIQUE | LSOA nimi on kujul „omavalitsus + kood“ (`Camden 028B`), see muster kehtib kõigil 6910 nimel. Londonis on omavalitsuseks linnaosa (borough). |
| klassifikaatorid | `smallint` surrogaat + `name` UNIQUE | Faktitabelid jäävad väiksemaks ja nimetuse parandus tehakse ühes kohas. |

## Kuupäevad

Kuupäevadele eraldi tabelit ei ole, sest aasta, kuu ja eelmise aasta sama kuu
saab PostgreSQL-i funktsioonidega (`extract`, `date_trunc`, `- interval '1 year'`)
otse veerust. Oluline on, et veerud oleksid kuupäevatüüpi, mitte tekst:

| Veerg | Lähteväärtus | Core tüüp | Väärtus |
|---|---|---|---|
| `crime.month`, `outcome.month` | `2014-06` | `date` | `2014-06-01` (kuu esimene päev) |
| `stop_search.searched_at` | `2015-03-02T16:40:00+00:00` | `timestamptz` | `2015-03-02 16:40:00+00` |

## Lähteandmetest välja jäetud veerud

| Veerg | Põhjus |
|---|---|
| `street.Context` | Alati tühi. Metaandmed: *„Currently, for newly added CSVs, this is always empty.“* |
| `stop_search.Policing operation` | Alati tühi (kõik 302 623 rida). |

Välja jäetud veerud jäävad staging'usse. Importija kontrollib igas failis, et need
on endiselt tühjad. Kui mõni neist täitub, logitakse kvaliteediprobleem, et
andmed ei kaoks märkamatult.
| `outcomes` asukohaveerud | Kattuvad 100% vastava kuriteo asukohaga. Seoseta tulemuste asukoht ei ole analüüsiks vajalik. Väärtused jäävad staging'usse ja kontrolli. |
| `LSOA name` | Viidud tabelisse `lsoa`. |
| `Location`, `Latitude`, `Longitude`, `LSOA code` | Viidud tabelisse `location`. |

## Profileerimisel leitud probleemid, mis mõjutavad struktuuri

Täielik kvaliteediprobleemide kirjeldus tuleb faili `docs/data_quality.md`.

1. **Sama `Crime ID` mitmel real** (76 198 ID-d, alati sama kuu piires). 9495
   juhul on read identsed. Ülejäänutel erineb `Last outcome category` (64 933) või
   isegi `Crime type` (18 588). Identsetest ridadest jääb alles üks. Erinevused
   lahendatakse allolevate reeglitega ja logitakse.

   **`Last outcome category` reegel.** Ridade järjekord failis ei ole
   ajaline järjekord: kõik sama ID read on samas kuus ja failis ning ajatempel
   puudub. Kontroll tulemuste failiga näitas, et faili esimene rida vastab
   viimasele tegelikule tulemusele 47% ja viimane rida 36% juhtudest. Enamikus
   konfliktides on üks väärtus päris tulemus ja teine vahestaatus, nt
   `Investigation complete; no suspect identified` vs `Status update unavailable`
   (34 674 korda). Vahestaatused on täpselt need 4 kategooriat, mida tulemuste
   failis ei esine: `Status update unavailable`, `Under investigation`,
   `Awaiting court outcome`, `Court result unavailable`. Reegel:
   1. päris tulemus on eelistatud vahestaatusele;
   2. kui alles jääb mitu väärtust, valitakse faili esimene rida;
   3. iga konflikt logitakse `ops` skeemi.

   Väli on informatiivne: analüüsiküsimused 3 ja 4 kasutavad tabelit `outcome`.
2. **Tulemus enne kuritegu:** 848 tulemuse kuu on varasem kui kuriteo kuu.
   Need on valesti sobitatud kohtulahendid (README, „Andmekvaliteet“). Need
   jäetakse core'i alles; küsimuses 4 arvestatakse ainult registreerimise kuul
   või hiljem saadud tulemusi.
3. **Asukoht puudub:** 34 678 kuriteol puuduvad koordinaadid ja LSOA ning
   `Location` on `No Location` (tulemustes `No location`). Core'is on
   `location_id` siis `NULL`.
4. **Tänavanime tähesuurus:** 31% ridadest on tänavanimi suurtähtedega
   (`STONE BUILDINGS` ja `Stone Buildings` samas punktis). `location` tabelisse
   salvestatakse üks kuju; eelistatakse mitte-suurtähelist.
5. **Asukoht väljaspool Londonit:** LSOA nimedes on 312 omavalitsust, neist 33
   on Londonis. 3948 kuritegu (0,13%) asub väljaspool Londonit, sh Walesis
   (`W01…` koodid). Read jäetakse alles ja märgitakse, sest kuriteo registreeris
   siiski Londoni politsei.
6. **`Reported by` = `Falls within`** kõigil ridadel. Mõlemad jäetakse alles,
   sest metaandmete järgi tähendavad need eri asju (kes edastas, kelle
   territooriumil). Tulevastes failides võivad need erineda.

## Avatud otsused

Tõlgendused (tulemus enne kuritegu, süüdistuse määratlus) on otsustatud ja
kirjas README peatükis „Andmekvaliteet“.

**Otsustatud:** korduval impordil asendatakse failis olevate kuude andmed
tervikuna (kustuta + lisa samas transaktsioonis). Nii jõuavad core'i ka allika
parandused.
