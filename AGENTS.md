# Werken aan Bronspoor

## Wijzigingspakketten en review

Toon vóór ieder samenhangend wijzigingspakket het concrete probleem, de aanpak,
de betrokken bestanden, een relevant alternatief en hoe je het resultaat
controleert. Wacht op Lowies akkoord voor je bestanden wijzigt.

Binnen een goedgekeurd pakket mag je zelfstandig relevante bestanden lezen en
aanpassen, de implementatie afronden, controles uitvoeren en problemen binnen
de scope oplossen. Leg een wezenlijk andere aanpak, nieuwe dependency,
databaseschemawijziging of uitbreiding van de scope eerst aan Lowie voor
en wacht op zijn akkoord.

Gebruik na implementatie en relevante controles de skill bronspoor-review voordat je het wijzigingspakket aan Lowie ter review aanbiedt. De AI-review bereidt Lowies beoordeling voor en vervangt zijn goedkeuring niet.

Toon de kern van de diff, de relevante bestanden, de reden voor de wijziging,
uitgevoerde controles en hun resultaten, resterende onzekerheden en maximaal
drie reviewpunten. Wacht op Lowies review vóór de volgende wijziging. Noteer
zijn goedkeuring alleen als hij die heeft gegeven. Commit, push en merge
uitsluitend op zijn expliciete opdracht.

## Codeafspraken

- Volg de bestaande Ruff- en Prettier-configuratie en behoud strict TypeScript.
  Gebruik duidelijke namen en bruikbare types. De bestaande naamgeving en
  componentindeling dienen voorlopig als praktische projectstandaard.
- Houd wijzigingen gericht. Scheid verantwoordelijkheden waar dat de code
  duidelijker of beter testbaar maakt. Leg belangrijke afwegingen uit en
  motiveer nieuwe abstracties, type-uitzonderingen en dependencies. Benoem
  bij een dependency het probleem, de noodzaak en een eenvoudiger alternatief.
- Valideer externe invoer en modeloutput aan de grens. Houd HTTP-afhandeling,
  verwerking en opslag herkenbaar. Houd transcriptie buiten de requestthread
  en gebruik asynchrone model-I/O. Maak fouten en time-outs zichtbaar, vermijd
  brede foutonderdrukking en verborgen fallbacks en behoud opgeslagen werk.
- Bewaak selectie en nieuwere gegevens tegen late UI-antwoorden. Maak
  laadstatussen en foutmeldingen duidelijk. Behoud toegankelijke labels en
  toetsenbordbediening bij UI-wijzigingen.
- Haal AI-citaten serverzijdig op uit bestaande transcriptpassages. Een exacte
  passage koppelt het citaat aan het transcript. De genormaliseerde bewering
  moet de betekenis daarvan getrouw weergeven. Controleer betekenis en het
  effect van transcriptcorrecties inhoudelijk bij wijzigingen aan AI-claims
  of transcriptverwijzingen.
- Bewaar bronherkomst en onderscheid AI, herkenningsregels en handmatige
  invoer. Presenteer zoekresultaten en rangschikking als onderzoeksmateriaal.
- Houd alle echte persoonsgegevens en vertrouwelijke interviewgegevens buiten
  Git, ook als die in opnames, transcripties, exports of testbestanden staan.
  Houd ook lokale appdatabases, geheimen en gegenereerde artefacten buiten Git.
  Kleine testfixtures mogen in Git als ze nodig zijn voor reproduceerbare
  tests en geen echte persoonsgegevens of vertrouwelijke interviewgegevens
  bevatten.
- Test concrete gedragsrisico’s. Gebruik de bestaande commando’s in README.md
  onder ‘Tests en kwaliteitscontroles’. Rapporteer live proeven afzonderlijk.
