# Bronspoor

Een lokale journalistieke werkruimte: **audio → transcript met tijdstempels → gemarkeerde claims → externe bronnen → eigen beoordeling**.

Gebouwd als een afgebakend prototype voor een technische sollicitatieproef. Geen account, betaalde API, cloudtranscriptie of verplichte AI-server. Er worden geen voorbeeldbronnen of vooraf gegenereerde AI-antwoorden in de applicatie geladen.

## Snel starten

Vereisten: **Python 3.10–3.13**, **Node.js 22.12+ of 24+**, npm en ongeveer 1 GB vrije ruimte voor dependencies en het standaardmodel. Gevalideerd op Windows met Python 3.10.6 en Node 24.16.0. Op Linux/macOS zijn de applicatiecode en API hetzelfde; die platformen zijn hier niet uitgevoerd.

Voer vanuit de repository uit, in twee terminals:

**Terminal 1 — backend (PowerShell)**

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements-lock.txt
.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

**Terminal 2 — frontend**

```powershell
cd frontend
npm ci
npm run dev
```

Open [de werkruimte](http://127.0.0.1:5173). De [interactieve API-documentatie](http://127.0.0.1:8000/docs) bevat gevalideerde request- en responseschema's.

Op Linux/macOS gebruik je `.venv/bin/python` in plaats van `.venv/Scripts/python`.

`requirements-lock.txt` legt de daadwerkelijk geteste Python-omgeving vast, inclusief testtools. `requirements.txt` en `requirements-dev.txt` bevatten de directe dependencies en toegestane versies voor bewuste updates. `package-lock.json` legt de frontendomgeving vast. Na een dependency-update opnieuw testen en de lockbestanden bijwerken.

### Whisper en offline gebruik

Het standaardmodel is **faster-whisper `base`, CPU, int8**: bruikbaar op een gewone laptop, met een bescheiden download. De eerste transcriptie downloadt het model via Hugging Face (circa 145 MB); daardoor duurt die langer. Daarna worden modelbestanden uit de lokale cache gebruikt. Audio wordt niet naar Hugging Face gestuurd. PyAV levert de decoder; een aparte FFmpeg-installatie is voor transcriptie niet nodig.

Whisper detecteert de audio­taal automatisch met `language=None`. Met `task="transcribe"` houdt het transcript de gesproken taal, onder andere Nederlands, Duits en Engels. De interface toont de gedetecteerde taal bij de audio en elk segment behoudt zijn begin- en eindtijd. Gebruik een meertalig model zoals `base` of `small`.

Optioneel vooraf downloaden en controleren:

```powershell
.venv/Scripts/python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
```

Voor een nauwkeuriger, zwaarder model: zet `$env:WHISPER_MODEL = 'small'` vóór het starten van de backend. `WHISPER_MODEL` accepteert ook een lokaal modelpad. Een volledig offline installatie vereist vooraf geïnstalleerde dependencies en een lokaal beschikbaar model. Bronzoeken heeft uiteraard internet nodig; er worden geen externe fonts of analytics geladen.

### Optioneel: echte AI-suggesties met Ollama

De standaardmodus gebruikt **deterministische herkenningsregels**, geen AI: getallen en enkele Nederlandse vergelijkingswoorden leveren maximaal twaalf suggesties op. De interface noemt deze expliciet *Herkenningsregel*. Meningen zonder zulke patronen worden niet geselecteerd. Dit is een beperkte maar bruikbare modus zonder LLM.

Voor AI: installeer en start [Ollama](https://ollama.com/), kies een lokaal instruction-model dat Nederlands en structured output ondersteunt en download het. Bijvoorbeeld:

```powershell
ollama pull qwen2.5:3b
# Start zo nodig in een andere terminal: ollama serve
$env:OLLAMA_MODEL = 'qwen2.5:3b'
.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Dit model is een configuratievoorbeeld, geen hier uitgevoerde modelbenchmark. De modelkwaliteit hangt af van model, taal en hardware. `OLLAMA_URL` is standaard `http://127.0.0.1:11434`; wijzig die alleen bewust. Met een externe URL verlaat het transcript je computer. Verwijder `OLLAMA_MODEL` om terug te keren naar herkenningsregels.

De lokale integratietest gebruikte het al beschikbare `qwen3:4b-instruct` op Ollama 0.40.4. Als dat model lokaal is geïnstalleerd, kun je die naam rechtstreeks in `OLLAMA_MODEL` zetten. Controleer de daadwerkelijk geïnstalleerde modelnamen met `ollama list` of de lokale `/api/tags`-route.

Ollama ontvangt maximaal de eerste **16.000 tekens aan volledige passages**. Het antwoord bevat maximaal twaalf voorstellen, of een lege lijst als geen passage geschikt is. Per keuze vraagt de app een passagenummer, een zelfstandige bewering in de gesproken taal, een claimtype, een korte verificatie-instructie en gerichte zoekwoorden. Pydantic valideert de JSON. De server controleert het nummer en haalt het letterlijke citaat uit het transcript. De app toont de bewering en de oorspronkelijke passage afzonderlijk.

De server slaat voor de hand liggende meningen en opname-introducties, gewijzigde numerieke waarden en dubbele beweringen met identieke woordvolgorde over. Begin van een zin, woordkeuze en context blijven moeilijk te beoordelen. Twee anders geformuleerde parafrases kunnen nog dubbel verschijnen. Het model kan transcriptiefouten overnemen of een statement verkeerd interpreteren. De journalist kan alle voorgestelde teksten corrigeren en spreekt het uiteindelijke oordeel uit. Bij ongeldige JSON of een onbekend passagenummer geeft de API een foutmelding en schrijft ze geen voorstellen weg.

## Gebruik

1. Upload audio of kies **Audio opnemen**. Microfoontoegang werkt op localhost of HTTPS en vereist browsertoestemming. Stoppen start de upload en transcriptie automatisch.
2. Wacht op het transcript. Een browserrefresh onderbreekt het werk op de server niet. Selecteer een eerdere opname via het keuzemenu.
3. Klik op een tijdstempel om audio vanaf dat punt te beluisteren. Corrigeer transcripttekst via **Bewerken**.
4. Selecteer tekst binnen één passage en kies **Markeer claim**, of markeer de hele passage. **Suggesties** vraagt herkenningsregels of het geconfigureerde Ollama-model op.
5. Pas claim, verificatiereden en zoekterm aan. Zoek kort en gericht; Engelse zoektermen werken vaak beter voor Crossref. Het bronzoeken gebeurt bewust op verzoek, zodat niet automatisch interviewtekst naar externe diensten gaat.
6. Lees de echte bronpagina's. Bewerk beschrijvingen en notities, verwijder irrelevante resultaten of voeg eigen bronlinks toe. Verander de claimstatus zelf. **Nagekeken** is een werkstatus, geen automatisch waarheidslabel.
7. Exporteer het dossier als JSON, inclusief oorspronkelijke bronmetadata, of verwijder een opname met alle gekoppelde gegevens.

Tekstselectie wordt per passage verankerd met Unicode-codepuntposities en een origineel citaat. Een transcriptcorrectie verandert bestaande citaten niet: de app waarschuwt wanneer een koppeling verouderd is. Tijdstempels blijven bij de oorspronkelijke audio en worden niet opnieuw uitgelijnd na tekstbewerking.

## Architectuur en keuzes

```text
React / TypeScript / Vite
  ├─ MediaRecorder → multipart upload
  ├─ Transcript → exacte selectie / correcties
  └─ Claims → redactie / expliciet bronzoeken
                    │ HTTP / JSON, /api
FastAPI             ▼
  main.py           HTTP-routes, validatie, use-casecoördinatie
  models.py         Pydantic request- en responsecontracten
  db.py             SQLite, transacties, foreign keys en initialisatie
  transcription.py  Transcriber-grens + lokale faster-whisper-adapter
  suggestions.py    herkenningsregels / optionele Ollama-adapter
  search.py         Wikipedia- en Crossref-adapters
                    │
  data/bronspoor.sqlite3 + data/audio/<uuid>.<ext>
```

- **Eén FastAPI-proces, één transcriptieworker.** Een thread voert modelinference uit, buiten de requestafhandeling. De client pollt alleen tijdens verwerking. Maximaal drie lopende/wachtende taken, inclusief uploads die nog worden verwerkt. Geen Celery, Redis, WebSockets of extra infrastructuur. Bij een serverherstart worden onderbroken taken eerlijk als mislukt gemarkeerd; opnieuw uploaden is dan nodig. Start niet met meerdere Uvicorn-workers.
- **SQLite via de standaardbibliotheek.** Geparametriseerde SQL, korte transacties, WAL en foreign-key-cascades. Tabellen worden bij de eerste start aangemaakt. Bestaande databases krijgen bij het opstarten een optionele kolom voor het claimtype. Oudere claims blijven leesbaar.
- **Duidelijke grenzen, weinig lagen.** HTTP-coördinatie blijft in `main.py`, externe integraties hebben aparte modules. Alleen voor transcriptie is een klein protocol nodig om dure inference onafhankelijk te testen. Testdoubles worden via de appfactory ingebracht; productie gebruikt altijd de echte adapter.
- **Pydantic + strict TypeScript.** Invoer en primaire responses zijn gevalideerd; React gebruikt gedeelde frontendtypes zonder `any`. De TypeScript-contracten worden in dit prototype handmatig onderhouden naast OpenAPI. Requests krijgen begrijpelijke foutmeldingen; dubbele suggesties overschrijven redactionele wijzigingen niet.
- **Geen frontendframework of state-library naast React.** Gewone CSS, beperkte lokale componentstate en `fetch` volstaan. Twee runtime-dependencies: React en React DOM. De interface werkt op desktop als split-screen en op mobiel onder elkaar, met toetsenbordbediening, labels en zichtbare focus.
- **Bewust geen waarheidsscore.** Een passende zoekterm of modelzin is geen bewijs. De journalist blijft verantwoordelijk voor context, bronrelevantie en uiteindelijke beoordeling.

### Bronnen zonder verzinsels

De backend zoekt parallel via de [MediaWiki REST-zoekroute](https://www.mediawiki.org/wiki/API:REST_API/Reference/en) en de [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/). Wikipedia gebruikt de gedetecteerde interviewtaal voor Nederlands, Duits en Engels, met Nederlands als standaard. De provider levert titels, artikelsleutels en tekstfragmenten. Crossref levert DOI's en, waar beschikbaar, auteurs, publicatienaam, jaar en abstract. De bronlink gaat via de DOI-resolver naar de publicatie. Beide diensten zijn zonder betaalde sleutel bruikbaar. Stel `SOURCE_CONTACT` in op een eigen project-URL of contactadres voor de [Wikimedia User-Agent](https://www.mediawiki.org/wiki/Wikimedia_APIs/Access_policy).

Elk zoekresultaat krijgt provider, zoekterm, tijdstip en een ongewijzigde oorspronkelijke metadata-snapshot. Titels, beschrijvingen, URL's en notities blijven bewerkbaar. Een aangepaste URL krijgt het label **Handmatig**; de originele metadata blijven beschikbaar via de JSON-export. Zelf toegevoegde links worden niet door de server bezocht en worden expliciet als niet gecontroleerd gemarkeerd. Er worden geen willekeurige URL's gescrapet of door een LLM verzonnen.

De app koppelt maximaal vier resultaten per provider en per zoekopdracht. Crossref beoordeelt eerst twaalf kandidaten op woordoverlap. Titelwoorden wegen dubbel en woorden die alleen in het abstract voorkomen wegen enkel. Resultaten met minder dan twee treffers vallen af, behalve bij een zoekopdracht met één betekenisvol woord. De bronkaart toont de treffers afzonderlijk, het publicatietype, de DOI en waar beschikbaar de oorspronkelijke publicatielink en uitgever. Wikipedia volgt de volgorde van zijn zoekmachine en wordt als achtergrondcontext aangeduid.

Een titel- of abstractmatch zegt waarom een resultaat verscheen. De inhoudelijke bewijskracht beoordeelt de journalist na het lezen van de bron. Woordoverlap kan synoniemen en vertalingen missen. Bij uitval van één provider levert de andere zijn resultaten met een zichtbare waarschuwing.

### Data en grenzen

- Audio, transcript, claims en wijzigingen staan standaard in `backend/data/`, buiten git. `DATA_DIR` kan vóór het starten worden gewijzigd. Browseropnames worden in geheugen opgebouwd tot stoppen; daarna worden ze lokaal geüpload.
- **100 MB en 30 minuten** per bestand. De uploadlimiet wordt bij het lezen gecontroleerd; de audiolengte na decoderen door Whisper/PyAV. Dit is geen harde RAM-limiet voor kwaadaardige of sterk gecomprimeerde bestanden. Onleesbare bestanden en audio zonder spraak krijgen een foutstatus.
- Bestandsnamen worden niet als opslagpad gebruikt. De server genereert UUID-paden. Handmatige links accepteren alleen HTTP(S), zonder credentials. React rendert externe tekst als tekst; providersnippets worden van markup ontdaan.
- Dit is een **lokale applicatie voor één journalist**: geen login, rollen, encryptie, multi-user-conflictoplossing of productiehardening. Bind de backend aan `127.0.0.1`. Publiceer dit prototype niet als publieke dienst zonder die zaken toe te voegen.
- Opgeslagen gegevens blijven bestaan totdat je ze verwijdert. Opname verwijderen wist ook transcript, claims en bronnen. JSON-exports en modelcaches worden daarmee niet verwijderd. Een cloudgesynchroniseerde werkmap (zoals OneDrive) kan lokale bestanden synchroniseren; gebruik voor vertrouwelijke interviews een geschikte niet-gesynchroniseerde `DATA_DIR`.
- De standaardconfiguratie verstuurt alleen expliciet ingevoerde zoektermen naar Wikipedia en Crossref. Lokale Ollama ontvangt transcriptpassages. De eerste modeldownload en package-installatie vragen internet.

## Implementatievolgorde binnen circa acht uur

| Stap | Richttijd | Afbakening |
| --- | ---: | --- |
| Repository en ontwerp | 0,5 u | Lege repository, gegevensmodel en servicegrenzen |
| Backend en opslag | 1,5 u | Uploads, worker, taakstatussen, transcript, CRUD |
| Claims en bronnen | 1,5 u | Selectieankers, suggesties, live providers, herkomst |
| Interface | 2 u | Opname, speler, split-screen, bewerking, foutstaten |
| Tests en documentatie | 2,5 u | Regressies, echte transcriptie, browserflow, README |

Dit is een scopeverdeling, geen claim over werkelijk bestede uren. Productie-infrastructuur, universele websearch, automatische verificatie en complexe diarization vallen buiten deze opdracht.

## Tests en kwaliteitscontroles

Vanuit de root:

```powershell
.venv/Scripts/python -m pytest backend/tests -q
.venv/Scripts/python -m ruff check backend scripts
.venv/Scripts/python -m ruff format --check backend scripts
.venv/Scripts/python -m pip check
```

Vanuit `frontend`:

```powershell
npm test
npm run build
npm run format:check
npm audit
```

De snelle tests downloaden geen modellen en gebruiken geen internet:

- Backend: upload → worker → transcript → suggestie → bewerking → bron → export → herstart → verwijderen; grensoverschrijdende passagekoppelingen; uploadfouten; herstel van onderbroken taken; bronherkomst; veilige linkinvoer; gedeeltelijke provideruitval; ongeldige Ollama-uitvoer en letterlijke citaatvalidatie.
- Frontend: upload en handmatig markeren via de API; zichtbare backendfouten; gedeeltelijke Unicode-tekstselectie; transcriptbewerking; geweigerde microfoontoegang; opname stoppen en vrijgeven van microfoontracks.

### Optionele live tests

Maak op Windows synthetische Nederlandse en Engelse testopnamen. Gebruik een PowerShell-runtime die de geïnstalleerde Nederlandse Windows-spraakstem kan zien. Hier werkte PowerShell 7 met Microsoft Bart.

```powershell
pwsh -NoProfile -File scripts/create-test-audio.ps1
```

Met beide servers actief en het standaardmodel beschikbaar:

```powershell
# Vanuit de root: echte Whisper-transcriptie en live bronzoeker via HTTP
.venv/Scripts/python scripts/smoke.py
# Met Ollama ingeschakeld in de backend
.venv/Scripts/python scripts/smoke.py --provider ollama

# Vanuit frontend: echte browser, echte API, echte Whisper, echte bronnen
npx playwright install chromium
npm run test:e2e
```

De API-test controleert een Nederlands transcript, letterlijke claimankers, beide bronproviders en opgeslagen claims. Na succes schrijft hij `artifacts/smoke-evidence-<provider>.json` en verwijdert hij zijn opname. De Chromium-onderzoekstest controleert transcriptcorrectie, selectie, bronnen, claim- en bronbewerking, opslag na refresh en mobiele breedte. Start de backend met `OLLAMA_MODEL` om daarbij ook een echte AI-claim en de bijbehorende originele passage te controleren. De tweede Chromium-test gebruikt de Engelse fixture als synthetische microfooninput voor de native MediaRecorder. De live tests zijn afhankelijk van netwerk, providerbeschikbaarheid en de synthetische stem.

## Wat is daadwerkelijk geverifieerd?

Zie [VALIDATION.md](VALIDATION.md) voor de uitgevoerde controles en waargenomen resultaten. Het verslag vermeldt welke tests testdoubles gebruikten en welke echte transcriptie, modelinference of externe requests uitvoerden.

De browsertests gebruiken synthetische Nederlandse en Engelse audio. De aanvullende transcriptiecontrole gebruikt een door een mens ingelezen Nederlands fragment. Duitse audio, opnamen met interviewruis of meerdere sprekers en een fysieke microfoon zijn buiten deze testronde gehouden.

## Mogelijke volgende stap

Voor uitbreiding eerst: transcriptiekwaliteit meten op echte Nederlandstalige interviews (ruis, accenten, meerdere sprekers), een passend lokaal Ollama-model evalueren, bredere zoekproviders onderzoeken en pas daarna authenticatie, migraties en een duurzame taakqueue toevoegen als de gebruikscontext dat vraagt.

Integratiedocumentatie: [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs), [FastAPI](https://fastapi.tiangolo.com/).
