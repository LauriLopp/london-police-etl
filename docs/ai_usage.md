# AI kasutamine

Kasutasin kodutöös AI-d kogu töö vältel: planeerimisel, koodi ja SQL-i kirjutamisel,
andmete uurimisel ja dokumentatsiooni koostamisel. Otsused tegin ise ning kogu
tulemuse vaatasin enne commit'imist üle.

## Tööriistad

| Tööriist | Kasutus |
|---|---|
| **Claude Code** (CLI, WSL 2 keskkonnas) | Peamine töövahend: failide lugemine ja kirjutamine, käskude käivitamine (Docker, psql, pytest) |
| **Claude Opus 5.5** | Peamine mudel koodi kirjutamisel ning lahenduse analüüsimisel kogu arenduse ajal |
| **Claude Sonnet 5.5** | Peamine arutluskaaslane töö planeerimise etapis |
| `dataviz` skill | Grafana töölaua graafikud ja paigutus |
| `web-fetch` alamagent | Välise dokumentatsiooni lugemine, täiendavate metaandmete uurimine |
| Claude Code'i mälu (`memory/`) | Kokkulepitud otsuste ja reeglite säilitamine sessioonide vahel (nt keelereeglid, commit'id teen ise) |

## Minu ja AI rollid

| Mina | AI |
|---|---|
| Ülesande tõlgendamine ja prioriteedid | Alternatiivide ja nende plusside/miinuste selgitamine |
| Arhitektuuri ja andmemudeli otsused | Andmemudeli, projekti struktuuri ja lahenduste ettepanekud |
| Andmekvaliteedi reeglite otsustamine | Profileerimine, probleemide leidmine ja kokkuvõtted |
| Kogu koodi ja dokumentatsiooni ülevaatus | Pythoni koodi, SQL-i, testide ja dokumentatsiooni kirjutamine |
| Git commit'id ja lõplik kontroll | Käivitamine, testimine ja puhtast seisust läbimäng |

## Tähelepanekud

- Enamikes rakendustes oli AI liiga agar, mistõttu tuli tihti esimese iteratsiooni lahendusi lihtsustada.
- Andmekvaliteedi järeldusi ei saa AI-lt kontrollimata üle võtta. Kõik probleemid tuli käsitsi üle vaadata ning leida nende potentsiaalne juurpõhjus.