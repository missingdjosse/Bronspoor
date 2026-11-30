# Demo en gesprek

## Demo van ongeveer zes minuten

Gebruik een synthetische of openbare, niet-vertrouwelijke Nederlandse opname. Zet één eerder verwerkt oefendossier klaar met een AI-voorstel, een vraag-antwoordfragment om te markeren en een bewaarde bron met zoekmetadata. Open dat dossier vóór de demo. Een verse opname is optioneel. De demonstratie gebruikt verder het voorbereide dossier en wacht nergens op Whisper, Ollama of een bronprovider.

| Tijd | Actie | Wat ik kan zeggen |
| --- | --- | --- |
| 0:00–0:45 | Open Bronspoor. Wijs de audiobalk en beide kolommen aan. | “Dit is een werkruimte voor onderzoeksvragen uit gesproken materiaal. De journalist bewaakt de betekenis, bronnen en onderzoeksstatus.” |
| 0:45–1:30 | Wijs opnemen en uploaden aan. Start desgewenst vóór 1:10 een korte upload en keer na de uploadbevestiging terug naar het oefendossier. Sla de upload over als de verbinding of microfoontoegang hapert. | “De server geeft snel een dossier terug. Whisper schrijft de tekst lokaal uit. Het transcript kan al gebruikt worden terwijl de modelanalyse loopt.” |
| 1:30–2:40 | Selecteer een vraag, het ontkennende antwoord en de beperking over meerdere passages en maak een controlepunt. | “De browser stuurt geordende segment-ID’s en offsets. De server bouwt het citaat uit de opgeslagen segmenten. Daardoor kan ik de claim samen met haar oorspronkelijke context terugzien.” |
| 2:40–3:30 | Open een AI-controlepunt. Toon het letterlijke citaat, de onderzoeksvraag en de secundaire werkformulering. Spring met Toon passages naar het transcript. | “Het model kan een mogelijke verificatiestap voorstellen. Een letterlijk citaat is controleerbaar. De afgeleide betekenis beoordeel ik zelf.” |
| 3:30–4:40 | Open **Alle bronnen** en toon eerst bij een bewaarde bron de titel, providerquery en één relevantiesignaal via **Waarom gevonden?**. Laat desgewenst zien waar je `steel tensile strength compressive loading` zou indienen. Een live zoekresultaat is optioneel binnen dit tijdblok. | “De aantallen horen bij de beperkte set van elke provider. Een hoog scorende tegenbron is bruikbaar. De score verklaart de vindbaarheid en zegt op zichzelf weinig over de kwaliteit van het bewijs.” |
| 4:40–5:35 | Bewerk een bronnotitie, wijzig de status, herlaad en exporteer het dossier. | “De wijziging blijft bewaard. De status-PATCH wijzigt alleen de onderzoeksstatus. De export bevat de dossiergegevens en bronherkomst.” |
| 5:35–6:10 | Toon zo nodig mobiel of open één bestand uit de codebespreking. | “Voor timing en foutpaden gebruik ik reproduceerbare tests. De afzonderlijke browser- en providerproeven staan in het validatieverslag.” |

## Welke code ik kan openen

| Vraag van de interviewer | Bestand en ingang |
| --- | --- |
| Hoe komt audio binnen en waar staat ze? | [Recorder.tsx](../frontend/src/Recorder.tsx), [main.py](../backend/app/main.py) bij de uploadroute, en [transcription.py](../backend/app/transcription.py). |
| Hoe worden lokale AI-taken gereserveerd? | [db.py](../backend/app/db.py), `reserve_analysis`, en [analysis.py](../backend/app/analysis.py), `AnalysisQueue`. |
| Waarom blijft het volledige citaat behouden? | [Transcript.tsx](../frontend/src/Transcript.tsx), `capture`, [context.py](../backend/app/context.py), `validate_context`, en [suggestions.py](../backend/app/suggestions.py). |
| Hoe gaan bronzoeken en gelijktijdige updates samen? | [search.py](../backend/app/search.py), `rank` en `search_sources`, de zoekroute in [main.py](../backend/app/main.py) en [ClaimCard.tsx](../frontend/src/ClaimCard.tsx). |
| Hoe weet je dat een foutpad werkt? | [test_flow.py](../backend/tests/test_flow.py), [test_providers.py](../backend/tests/test_providers.py), [flow.test.tsx](../frontend/src/flow.test.tsx) en [live.spec.ts](../frontend/e2e/live.spec.ts). |

## Vijftien technische interviewvragen

1. **Wat is de technisch belangrijkste gebruikersflow?** Upload of opname levert een wachtrijdossier. De backend verwerkt er tijdgestempelde segmenten bij. De journalist selecteert of opent een controlepunt, onderzoekt bronnen en bewaart de resultaten bij dat dossier.
2. **Waarom een API naast React?** De backend beheert tijdelijke bestanden, modelaanroepen, transacties en validatie. De browser beheert interactie en navigatie. De API is daardoor afzonderlijk testbaar.
3. **Waarom TypeScript én Pydantic?** TypeScript controleert frontendgebruik bij buildtijd. Pydantic valideert echte requests en responses in Python. TypeScript controleert een JSON-respons tijdens runtime alleen als daar expliciete validatie voor is geschreven.
4. **Waarom SQLite?** Een lokale databank zonder aparte installatie past bij de schaal en demo. Transacties en foreign keys zijn beschikbaar. Ik zou bij meerdere schrijvende processen en teams overstappen naar een serverdatabase.
5. **Waarom faster-whisper?** Een lokaal meertalig model geeft tekst en tijdstempels. Met `WHISPER_LANGUAGE=nl` kan ik taaldetectie voor deze omgeving omzeilen. De kwaliteit wisselt bij ruis, accenten en namen.
6. **Waarom Ollama en wat als het faalt?** Het werkt lokaal zonder verplichte betaalde dienst. Analyse wordt als fout weergegeven en kan expliciet opnieuw worden gestart. Herkenningsregels zijn een afzonderlijke geconfigureerde modus.
7. **Kan een AI-claim een citaat verzinnen?** De server reconstrueert het citaat uit geldige segmenten. Een werkformulering kan nog steeds een ontkenning missen. Daarom zijn citaat en AI-interpretatie apart te bekijken.
8. **Waarom Unicode-codepunten?** JavaScript telt in UTF-16-code-eenheden, Python indexeert strings op codepunt. Een emoji kan anders alle volgende offsets verschuiven. De browser converteert vóór verzending en de server controleert het resultaat.
9. **Hoe past een vraag en antwoord in één claim?** De claim bewaart geordende bereiken per segment, inclusief gedeeltelijke begin- en eindsegmenten. Het citaat wordt in passagevolgorde samengesteld. Eén controlepunt kan dan de vraag, ontkenning en voorwaarde omvatten.
10. **Wat gebeurt er na een transcriptcorrectie?** De tijd blijft aan de originele audio gekoppeld. Bestaande fragmenten worden met huidige tekst vergeleken. Een gewijzigde koppeling krijgt een waarschuwing en het opgeslagen citaat blijft raadpleegbaar.
11. **Waarom een eenvoudige zoekscore?** Journalisten kunnen terugzien welk term- of onderwerpsignaal telt. Beide providers gebruiken dezelfde beoordeling en titelmatches wegen zwaarder. De afweging is dat alternatieve formuleringen en schaarse metadata treffers kunnen missen.
12. **Hoe voorkom je dubbele of overlappende verwerking?** Analyse wordt in SQLite atomair gereserveerd en via één lokale consument uitgevoerd. Een laat zoekantwoord kan bij zijn eigen claim worden bewaard zonder de nieuwste query te herstellen. De UI bewaakt losse zoek- en leesversies.
13. **Hoe blijven vorige gegevens intact?** Opslag gebruikt foreign keys, voorwaardelijke updates en een uniciteitsregel. De status-PATCH laat de overige velden staan. Een oorspronkelijk gevonden bronlink blijft herleidbaar na een handmatige linkbewerking.
14. **Wat testen je suites werkelijk?** Backendtests gebruiken echte FastAPI-routes en tijdelijke SQLite met deterministische doubles voor model- of provideruitkomsten. Vitest controleert componentgedrag en races. De optionele Chromium-tests openen de app en raken echte lokale modellen en bronproviders waar aangegeven. CI-status en live resultaten worden afzonderlijk bijgehouden.
15. **Wat zou je anders bouwen voor productie?** Ik zou gebruikers en dossiers expliciet autoriseren, audio en secrets volgens een bewaarbeleid opslaan, herstel testen, de jobs duurzaam maken en transcriptie en bronrelevantie evalueren op een representatieve, rechtmatig verkregen set. Daarna zou ik uitgebreidere zoek- en observatiemogelijkheden toevoegen op basis van gemeten uitval.

## Mijn werkwijze met Codex

Ik gebruik Codex om bestaande code te onderzoeken, een afgebakend wijzigingspakket voor te stellen, te implementeren en gericht te reviewen. Voor contextselectie en bronrelevantie verliep dit via een voorstel, mijn akkoord, implementatie, controle en een afzonderlijk commitakkoord. Voor de frontendherwerking beoordeel ik na het validatieverslag ook de acceptatiecontrole voordat ik een definitief akkoord geef. [AGENTS.md](../AGENTS.md) legt onder meer scope, gegevensbescherming, testgebruik en het expliciete Git-akkoord vast. De [projectskill](../.agents/skills/bronspoor-review/SKILL.md) helpt concrete regressies, bewijs en verbeterpunten gescheiden te houden. De skill rapporteert haar bevindingen. Mijn beoordeling bepaalt het vervolg.

Drie concrete voorbeelden uit de projectreviews:

- Een claimformulier dat vanaf een oude waarde was geopend kon een recentere zoekterm terugschrijven. De beperkte wijziging laat de zoekterm weg als hij in het formulier niet is aangepast.
- Een providerlink kon na normalisatie te lang worden. De URL wordt vóór opslag gecontroleerd. Een oudere te lange herkomstlink kan het laden van de bron met notities niet blokkeren.
- Een vakterm matchte doordat het einde van een fragment en het begin van een aparte beschrijving samenvielen. De scorer zoekt meerwoordtermen per veld.

De geautomatiseerde controles volgen dezelfde repo-commando’s als de voorbereide GitHub Actions-workflow. Geslaagde lokale tests, live proeven en een daadwerkelijke CI-run hebben elk hun eigen bewijs. Zie [VALIDATION.md](../VALIDATION.md).

## Checklist op de dag van het gesprek

- Open de lokale werkruimte, controleer backend, Nederlandse taalinstelling en het gekozen Ollama-model.
- Zet een korte synthetische opname en een eerder verwerkt oefendossier klaar.
- Controleer microfoontoegang en afspelen. Houd upload paraat.
- Open de kernbestanden uit de tabel en één echte bronlink vooraf.
- Maak een proefexport en controleer dat er uitsluitend demo-inhoud in staat.
- Controleer vooraf of de AI-claim, bronherkomst en notities in het oefendossier zichtbaar zijn. Gebruik de opgeslagen gegevens tijdens de demo en geef aan wanneer je optioneel live zoekt.
- Loop de demo eenmaal op tijd door en sluit persoonlijke dossiers of meldingen.
