# Nexovia Hub • Offline kluis

Gebruik op deze pc **Start-Nexovia-Kluis.cmd**. De starter gebruikt de Python-omgeving van dit project. Op een andere vertrouwde computer heb je Python met Tk en cryptography 50.0.0 nodig. Controleer de herkomst van de tool en start hem met `python -I offline_vault.py` in die omgeving.

## Begin met een oefenbestand

1. Kies **Sleutelpaar maken**. Maak een eigen paar per school of organisatie. Kies een lange, unieke wachtzin en bewaar die apart in een wachtwoordmanager. Sla de sleutels buiten je projectmap en buiten gedeelde mappen op. Maak een beveiligde offline reservekopie van de privésleutel. Test deze kopie.
2. Open als owner of schoolbeheerder de bestaande kluis. Kies **Store an offline-encrypted file** en kopieer de werkruimtecode. Deze code is geen wachtwoord.
3. Kies **Tekst versleutelen** in de lokale tool. Selecteer de vertrouwde publieke sleutel, plak de code en kies een onschuldig UTF-8-tekstbestand van maximaal 190 KiB. Gebruik bij een andere ontvanger alleen een publieke sleutel waarvan je de herkomst onafhankelijk hebt bevestigd.
4. Upload uitsluitend **.nvx** via het nieuwe formulier. Noteer de referentie in de kluis bij het controlebewijs. De server checkt het formaat en de werkruimtecode. Hij kan de inhoud en de ontvanger niet controleren. Het gewone uploadformulier versleutelt pas op de server.
5. Vraag de download aan. Bevestig met de e-mailcode. Kies **Bestand controleren en openen** in de lokale tool. Selecteer de download, het oorspronkelijke controlebewijs en je privésleutel. Voer je wachtzin uitsluitend lokaal in. Vergelijk het resultaat met je originele tekst voordat je vertrouwelijke bestanden gebruikt.

| Bestand | Gebruik |
|---|---|
| .nvprivate | Privésleutel. Nooit uploaden of delen. |
| .nvpublic | Publieke sleutel die de afzender nodig heeft. |
| .nvx | Versleutelde kopie voor de kluis. |
| .nvreceipt | Controlebewijs voor precies één bestand. Bewaar dit apart en geef het via een vertrouwd kanaal aan de ontvanger. |
| .txt | Leesbare lokale tekst. Bescherm deze zelf. |

Het controlebewijs is een SHA-256-controlegetal. Het bewijst op zichzelf geen identiteit. Wie zowel pakket als bewijs kan vervangen, kan een ander pakket aanbieden. Bewaar de originele bewijzen onafhankelijk van de website. De sleutels staan los van je inloggegevens. Een wachtwoordreset herstelt ze niet. Bewaar oude sleutels zolang je nog bijbehorende bestanden hebt.

## Wat blijft hetzelfde?

De bestaande kluis, database, e-mailcontrole, gebruikslimieten en back-ups blijven in gebruik. De extra versleuteling geldt alleen bij gebruik van de lokale tool. Bestaande bestanden krijgen deze laag niet vanzelf. Verwijder geen oude kopie voordat je herstel hebt getest. Verwijderen op de site wist geen lokale downloads. De site kan bestanden nog steeds verliezen of ontoegankelijk maken. Voor deze optie is geen tweede server nodig.
