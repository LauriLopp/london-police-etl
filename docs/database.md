# Andmebaasi struktuur

Dokument kirjeldab `staging`, `core` ja `ops` skeemi. `reporting` skeemi vaated
on kirjeldatud [README-s](../README.md#5-impordi-aruanne) (impordi aruandlus ja
analüüsiküsimused), andmekvaliteedi kontrollid ja leitud probleemid failis
[data_quality.md](data_quality.md).

Andmevoog: `CSV -> staging.* (tekst) -> kontrollid -> core.* (tüübitud, võtmetega)`

## Staging

Staging-tabelid sisaldavad CSV toorandmeid, kus kõik veerud on `text` tüüpi ja
ridu ei muudeta. Kõik read jõuavad andmebaasi ka siis, kui nende väärtused on
vigased.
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
        bigint import_file_id PK "ops skeem, vt Ops"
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
`stop_search`), asukohatabelid (`location` → `lsoa` → `local_authority`). Tõlgendused (nt millised tulemused loetakse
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
        bigint import_file_id PK "ops skeem, vt Ops"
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
| `ops.import_file` | Iga imporditud või importida proovitud fail: MD5, andmestik, staatus (`running`, `success`, `failed`, `skipped`), ridade arv, tagasi lükatud read, failis olevad kuud, transformi sammude kaupa lisatud read (`stats`) ja veateade. Sama MD5-ga faili ei impordita teist korda. |
| `ops.data_issue` | Andmekvaliteedi probleemid. Kirjetaseme probleemil on `source_line_no` (rea number failis), failitaseme probleemil mitte. Vead on jagatud kolme kategooriasse: `rejected` (rida ei jõua core'i), `warning` (rida jõuab core'i, väärtus vajab tähelepanu) või `info` (teadaolev omadus, nt eemaldatud duplikaat, piirkond väljaspool Londonit). Tagasi lükatud rea algväärtused on veerus `raw_row`. |


## Lähteandmetest välja jäetud veerud

| Veerg | Põhjus |
|---|---|
| `street.Context` | Alati tühi. Metaandmed: *„Currently, for newly added CSVs, this is always empty.“* |
| `stop_search.Policing operation` | Alati tühi (kõik 302 623 rida). |
| `outcomes` asukohaveerud | Kattuvad 100% vastava kuriteo asukohaga. Seoseta tulemuste asukoht ei ole analüüsiks vajalik. Väärtused jäävad staging'usse ja kontrolli. |
| `LSOA name` | Viidud tabelisse `lsoa`. |
| `Location`, `Latitude`, `Longitude`, `LSOA code` | Viidud tabelisse `location`. |

Välja jäetud veerud jäävad staging'usse. Importija kontrollib igas failis, et need
on endiselt tühjad. Kui mõni neist täitub, logitakse kvaliteediprobleem, et
andmed ei kaoks märkamatult.

## Profileerimisel leitud probleemid, mis mõjutavad andmebaasi struktuuri

Täielik kvaliteediprobleemide kirjeldus on failis [data_quality.md](data_quality.md).

1. **Sama `Crime ID` mitmel real** (vt [probleemid 1, 3 ja 4](data_quality.md#lähteandmetes-leitud-probleemid)):
   1. päris tulemus on eelistatud vahestaatusele;
   2. kui alles jääb mitu väärtust, valitakse faili esimene rida;
   3. iga konflikt logitakse `ops` skeemi.

   Väli on informatiivne: analüüsiküsimused 3 ja 4 kasutavad tabelit `outcome`.
2. **Tulemus ajaliselt enne kuriteo registreerimist:** Tõenäoliselt on tegu valesti sobitatud kohtulahenditega, need
   jäetakse core'i alles (vt [Tulemus enne kuriteo registreerimist](data_quality.md#tulemus-enne-kuriteo-registreerimist)).
3. **Asukoht puudub:** 34 678 kuriteol puuduvad koordinaadid ja LSOA ning
   `Location` on `No Location` (tulemustes `No location`). Core'is on
   `location_id` siis `NULL`.
4. **Tänavanimede suurtähe kasutus:** kasutatakse läbivalt kahte kirjaviisi: läbiv suur täht (`STONE BUILDINGS`) ja suur algustäht (`Stone Buildings`). `location` tabelisse
   salvestatakse üks kuju; eelistatakse suure algustähega vormi.
5. **Asukoht väljaspool Londonit:** Read jäetakse alles ja märgitakse, sest kuriteo registreeris
   siiski Londoni politsei (vt [probleem 6](data_quality.md#lähteandmetes-leitud-probleemid)).
6. **`Reported by` = `Falls within`** kõigil ridadel. Mõlemad jäetakse alles,
   sest metaandmete järgi tähendavad need eri asju (edastaja ja piirkond). Tulevastes failides võivad need erineda.