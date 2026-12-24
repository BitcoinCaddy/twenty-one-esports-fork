# BTCRecover

Gib Seed-Wörter, Schlüssel und Passwörter nur in die Weboberfläche dieses Dienstes ein. Nie in einen KI-Chat, und nie per Spracheingabe: Dabei können sie bei fremden Anbietern landen.

## Documentation

- [BTCRecover-Dokumentation](https://github.com/3rdIteration/btcrecover/tree/master/docs) — alle Wallets, die Regeln für Bausteine und Beispiele für den Expertenmodus (Englisch)

## Was du auf StartOS bekommst

- **Eine Weboberfläche** auf Deutsch und Englisch mit geführten Formularen für Wallet-Passwörter, fehlende oder vertauschte Seed-Wörter, Passphrasen und BIP38-Paper-Wallets.
- **Keinen Netzwerkzugriff.** Der Dienst trennt sich beim Start selbst vom Netz. Er kann deine Eingaben nirgendwohin schicken.
- **Nichts auf der Festplatte.** Eingaben, Dateien und Ergebnisse liegen nur im Arbeitsspeicher und verschwinden mit „Alles löschen“ oder einem Neustart des Dienstes. Sie sind deshalb auch in keinem Backup.
- **Die Prüfung „Abschottung“** (Isolation) auf der Seite des Dienstes. Sie zeigt, ob beides auf deinem Server wirklich gelungen ist.

## Einrichten

1. Führe die Aufgabe **Passwort erstellen** (Create Password) aus und speichere das Passwort in deinem Passwortmanager. StartOS kann es kein zweites Mal anzeigen.
2. Starte den Dienst, öffne die **Weboberfläche** (Web UI) und melde dich an.
3. Starte dort den **Selbsttest**. Er findet drei bekannte Geheimnisse und misst, wie viele Versuche dein Server pro Sekunde schafft.

## Suchen

1. Wähle, was dir fehlt, und fülle das Formular aus. Je mehr du noch weißt, desto besser: Jede offene Stelle vervielfacht die Dauer.
2. Bei Seeds und Passphrasen brauchst du eine Adresse oder den xpub der Wallet. Daran erkennt die Suche den Treffer.
3. Du kannst die Seite schließen. Dauert eine Suche länger als fünf Minuten, meldet StartOS, wenn sie zu Ende ist.
4. Schreib das Ergebnis auf Papier, schick die Coins an eine neue Wallet und klicke auf **Alles löschen**.

### Wallet-Passwörter

Nimm wenn möglich den **Auszug** statt der Wallet-Datei. Ein kleines Skript erzeugt ihn auf dem Computer, auf dem die Wallet liegt. Er reicht zum Testen von Passwörtern, aber nicht, um an deine Coins zu kommen. Sie bleiben also sicher, selbst wenn es der Server nicht wäre.

### Eine Suche nach einem Neustart fortsetzen

Bei langen Suchen schreibt der Dienst alle fünf Minuten in seine Logs, wie weit er ist, zum Beispiel `bip38: searching 84000 of 200000`. Gib dieselben Angaben noch einmal ein und trage die erste Zahl unter **Mehr Einstellungen** bei **Bereits geprüfte Kandidaten überspringen** ein. Bei einzelnen Seed-Wörtern geht das nur, wenn du unter **Falsche oder fehlende Wörter** eine feste Zahl gewählt hattest.

### Passwort der Weboberfläche ändern

Die Aktion **Passwort erstellen** erzeugt jederzeit ein neues. Dabei startet der Dienst neu und löscht alles, auch eine laufende Suche.

## Grenzen

- **Server und Browser sind online.** Bei großen Beträgen ist es sicherer, einen echten Seed nur auf einem Computer ohne Internet einzugeben.
- **Es rechnet nur der Prozessor.** Ein oder zwei fehlende Seed-Wörter sind gut machbar, drei dauern Tage bis Monate. BIP38 schafft nur wenige Versuche pro Sekunde.
- **Ohne Adresse oder xpub** findet dieses Paket keinen Seed. Die riesige Adressdatenbank von BTCRecover ist nicht enthalten.
- **Nicht enthalten** sind Grafikkarten-Unterstützung sowie Solana, Tron, Cosmos, Polkadot, Tezos, Stellar, Hedera, MultiversX, Groestlcoin und Ethereum-Validatoren.
