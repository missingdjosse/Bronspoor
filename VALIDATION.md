# Definitieve validatie · 29 november 2026

Uitgevoerd op Windows met Python 3.10.6, Node.js 24.16.0 en Ollama 0.40.4. Voor AI is het aanwezige lokale Qwen-model `qwen3:4b-instruct` gebruikt.

| Controle | Resultaat | Wat draaide er? |
| --- | --- | --- |
| Backend | 15 geslaagd | FastAPI, echte routes en tijdelijke SQLite. Testdoubles voor Whisper, Ollama en externe zoekproviders. |
| Frontend | 6 geslaagd | Vitest/jsdom met nagebootste HTTP- en browserinterfaces. |
| Chromium | 2 geslaagd | Synthetische Nederlandse upload met echte Whisper, Ollama en bronzoeken. Native microfoonopname met synthetische Engelse input. |
| Gerichte lokale Ollama-proef | Geslaagd | Eén statistische, één historische en één wetenschappelijke bewering uit zeven tekstpassages. |
| TypeScript en Vite | Geslaagd | `npm run build` voert de TypeScript-controle en productiebuild uit. |
| Ruff | Geslaagd | Lint en formattering voor backend en scripts. |
| Prettier | Geslaagd | Controle op frontend en browsertests. |
| Schone installatie | Geslaagd | Python-lockbestand in een nieuwe venv en `npm ci` in een apart testpad. Beide diensten daarna opnieuw gestart. |
| Dependencycontrole | Geslaagd | `pip check` gaf geen conflicten. npm meldde nul bekende kwetsbaarheden bij de schone installatie. |

De gerichte backendtests dekken letterlijke passageankers, onbekende modelpassages, niet-toegestane citaat- en bronvelden, bewust overgeslagen selecties, meningen, generieke uitspraken, cijferwijzigingen, duplicaten en opslag van claimtype. Voor bronnen zijn titelrangschikking, abstracttreffers, ontbrekende metadata, providerfouten en behoud van bronherkomst gecontroleerd.

De geslaagde browserworkflow corrigeerde het Nederlandse transcript, selecteerde tekst met de muis en maakte een handmatige markering. Daarna gaf de echte modelserver drie voorstellen. De test opende bij het kookpuntvoorstel het exacte, gecorrigeerde citaat. Vier Crossref-bronnen waren aan de handmatige claim gekoppeld. De controle bewerkte een claim en een bron, herlaadde de pagina en zag beide wijzigingen terug. De weergave op 390 px had geen horizontale overflow. De tweede test codeerde microfooninput via de native MediaRecorder, uploadde WebM, wachtte op het transcript en verwijderde de betreffende testopname. De volledige suite duurde 2,9 minuten.

In de browseruitvoer was de opname-introductie weg. Een algemene uitspraak over journalistieke werkwijze verscheen nog wel, en een transcriptiefout in een ander voorstel bleef staan. Het model biedt dus bruikbare startpunten voor onderzoek met wisselende redactionele kwaliteit.

De gerichte modelproef bevatte een fictief bevolkingscijfer voor Mereldorp, de val van de Berlijnse Muur en het kookpunt van zuiver water. Daarnaast bevatte de invoer een mening, een algemeenheid, een duplicaat en een onopgeloste verwijzing. De laatste proef gaf exact de drie bedoelde claimtypes terug, met originele passageankers. Eerdere proeven accepteerden een te algemene of contextloze passage. Eén Ollama-aanvraag tijdens overlappende tests overschreed de limiet van 120 seconden. De geslaagde voorbeelden staan lokaal in `artifacts/final-claim-examples.json`.

## Menselijke Nederlandse spraak

Faster-whisper `base` decodeerde en transcribeerde een ingelezen Nederlandse Ogg-opname van **48,40 seconden**. Het model detecteerde `nl` en gaf negen passages met tijdstempels. De strenge woordcontrole uit de eerste proef faalde: Whisper herkende de artikeltitel “Dorpsgek” als “Dorbschek”. De taaldetectie en tijdstempels slaagden in de daaropvolgende controle. Dit was voorgelezen spraak, zonder de omstandigheden van een echt interview.

Opname: [Dorpsgek, ingelezen door JanvanGoyen, Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Nl-Dorpsgek-article.ogg), [CC BY-SA 3.0 NL](https://creativecommons.org/licenses/by-sa/3.0/nl/). Het originele bestand is uitsluitend als lokaal testmateriaal gebruikt en staat buiten Git.

## Echte externe bronnen

Twee opeenvolgende zoekopdrachten leverden vier Wikipedia-pagina's op voor `kookpunt water` en vier Crossref-records voor `water boiling atmospheric pressure`. De Wikipedia-link verwees onder meer naar [Kookpunt](https://nl.wikipedia.org/wiki/Kookpunt). Het hoogst gerangschikte Crossref-record had alle vier de zoekwoorden in de titel en verwees via DOI naar [Transient Boiling of Water at Atmospheric Pressure](https://doi.org/10.1615/ihtc3.1040). Andere resultaten waren zijdelings relevant, waaronder een publicatie over natriumkoken. Een parallelle proef kreeg HTTP 429 van Crossref bij één zoekopdracht. Wikipedia-resultaten en de providerwaarschuwing kwamen wel terug.

## Repositorystatus

De volledige lijst met toevoegbare bestanden en de Git-status zijn bekeken. De SQLite-database, virtuele omgevingen, buildresultaten, tijdelijke testdata en `.env`-bestanden vallen onder de ignore-regels. Een gerichte scan op gangbare sleutelpatronen vond geen treffers in de toevoegbare bestanden. De repository had geen commits en de projectbestanden zijn nog niet gestaged.

## Redactionele werkruimte · 30 november 2026

| Controle | Resultaat | Testomgeving |
| --- | --- | --- |
| Pytest | 38 geslaagd | Echte FastAPI-routes en tijdelijke SQLite. Testdoubles voor Whisper, Ollama en providers waar vereist. |
| Vitest | 15 geslaagd | Nagebootste HTTP- en browserinterfaces, inclusief meersegmentselectie, vertraagde zoekacties, onderzoeksstatus en focus in een gefilterde lijst. |
| Chromium | 2 geslaagd | Echte backend, Whisper en lokaal Ollama met synthetische Nederlandse input. De bronzoekflow gebruikte Wikipedia en Crossref. De opnametest gebruikte native MediaRecorder met een nagebootste microfoon. |
| TypeScript, productiebuild, Ruff, Prettier en Git-diff | Geslaagd | Lokale projectcommando’s. |

De Chromium-flow controleerde upload, transcriptietaal, automatische suggesties, letterlijke citaten, bladeren tussen lijst en transcript, bronzoeken en bewerken, de status-PATCH en de foutmelding na een geïnjecteerde HTTP 503, herladen, JSON-export en mobiele navigatie. De test selecteerde ook gedeeltelijke tekst over twee passages en vergeleek de opgeslagen spanlijst en het zichtbare citaat. De afzonderlijke opnametest gebruikte synthetische audio als microfooninvoer.

De visuele controle gebruikt een geïsoleerd synthetisch dossier. De getoonde vraag, ontkenning en beperking zijn fixturetekst. De bronlinks en oorspronkelijke zoekmetadata komen uit een eerdere live providerproef. De gewone werkruimte is afzonderlijk gecontroleerd via `http://127.0.0.1:5173/` met haar normale backend en bestaande dossiers.

Bij de daaropvolgende acceptatiecontrole slaagden 16 frontendtests, inclusief de regressietest voor een vertraagde bronverversing bij een gelijktijdige statuswijziging. Deze resultaten zijn lokaal gemeten. De [Checks-workflow op GitHub](https://github.com/missingdjosse/Bronspoor/actions/workflows/checks.yml) rapporteert afzonderlijk per commit.
