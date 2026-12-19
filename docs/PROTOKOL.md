# Protokol termostatu PT32 WiFi

Popis vychází z odposlechu komunikace aplikace **EOB PT-WIFI** s termostatem (firmware 14.03).
Výrobce protokol nezveřejnil; co tu není uvedeno jako ověřené, je odhad.

> ⚠️ Integrace zapisuje jen položky, jejichž zápis aplikace prokazatelně posílá. Pokud budete
> zkoumat další položky, nezapisujte hodnoty, které aplikace neposílá – termostat je může
> přijmout a uložit i nesmyslné.

## Cesta ke cloudu

Termostat komunikuje jen šifrovaně (TLS, port 8883) s cloudem výrobce, lokální řízení proto
není možné. Integrace se připojuje stejně jako aplikace:

1. **Přihlášení** – `POST https://data.elektrobock.cz/api/Auth/login` s `{"userName", "password"}`
   → `authToken`, `id`.
2. **Seznam zařízení** – `GET /api/UsersDevices/withFcmData?userId=<id>` s hlavičkou
   `Authorization: Bearer <authToken>`. PT32 WiFi má `deviceType` 0; z odpovědi je potřeba
   `uniqueIdentifier`, `mqttPass`, `name` a `firmwareVersionStringFromDevice`.
3. **MQTT přes WebSocket** – `wss://mqtt.elbock.cz:8081/wss`, uživatel `PTWIFI_<uid6>`
   (`uniqueIdentifier` doplněný nulami na 6 číslic), heslo `mqttPass`.
   - příkazy do `PTWIFI/I/<uid6>`,
   - odpovědi z `PTWIFI/O/<uid6>`.

   Broker povolí i odběr `PTWIFI/I/<uid6>` (je vidět, co posílá aplikace). Odběr `#` nebo
   `PTWIFI/#` broker potrestá odpojením.

## Rámec

Zprávy jsou v base64. Rámec:

```
[hlavička 2 B][délka 2 B][položka][položka]…
```

- hlavička požadavku **musí** být `7FFF` (jinou termostat odmítne chybou `37DD 4002`),
- odpověď má hlavičku `FFFF`,
- v délce je nastavený příznak `0x4000` (skutečná délka = `délka & 0x3FFF`).

Položka:

```
[typ 2 B][délka 2 B][data]
```

Bit `0x8000` v typu znamená čtení (`8002` = přečti stav). Termostat odpovídá položkou
s nastaveným bitem a aktuální hodnotou – i na zápis, takže odpověď slouží jako potvrzení.

## Položky

| Typ | Směr | Význam |
|---|---|---|
| `0x0001`, `0x0008` | čtení | čítač změn |
| `0x0002` | čtení | stav (viz níže) |
| `0x0002` | zápis | 3 B: `[program][režim][teplota × 2]` |
| `0x0003` | čtení | firmware: `14 03 …` = verze 14.03 (číslice jsou šestnáctkové) |
| `0x0005` | čtení / zápis | nastavení času: `[pásmo]` (posun od GMT v hodinách, GMT+1 = `01`), 11 B zatím nezmapovaných pravidel (`01 08 01 07 0b 0a 08 15 07 00 00`, nejspíš letní čas) a za nimi adresa NTP serveru jako text (výchozí `?`) |
| `0x0007` | čtení / zápis | hodiny `rr mm dd hh mm ss`; aplikace při otevření zapíše místní čas |
| `0x000D` | čtení s 1 B čísla / zápis | program 1–9 (viz níže) |
| `0x000E` | čtení / zápis | dovolená `[rr mm dd hh mm od][rr mm dd hh mm do][teplota × 2]`, termostat zápis potvrdí stejnými daty; výchozí hodnota `15 02 01 00 00 15 02 01 00 00 1e` |
| `0x0013` | zápis | 8 B (dvě 32bitová čísla, little endian); aplikace je zapíše při otevření obrazovky Geofence a termostat je vrátí beze změny – význam nezmapovaný, integrace nepoužívá |
| `0x0022` | dotaz s 1 B `00` | doba provozu kotle `[stovky hodin][hodiny 0–99][minuty]`: `00 57 16` = 87:22, `03 18 05` = 324:05 |

### Stav (`0x0002`)

| Bajt | Význam |
|---|---|
| 0 | skutečná teplota, celé °C |
| 2 | desetiny skutečné teploty |
| 3 | číslo aktivního programu |
| 4 | `1` = auto (program), `0` = manuál |
| 5 | nastavená teplota × 2 (ve vypnutém stavu 0) |
| 6 | `0x40` = kotel sepnutý, `0x04` = vypnuto |
| 7 | příznaky: `0x20` = čas z NTP, `0x01` = zapnutá dovolená, `0x80` = auto s dočasnou ruční teplotou (do dalšího úseku programu) |

Režim při zápisu: auto `0x21`, manuál `0x20`, vypnuto `0x24` (`0x20` = ponechat NTP).
Zápis auto drží zapsanou teplotu jako dočasnou, dokud program nepřejde do dalšího úseku; když se zapíše
teplota aktuálního úseku programu, příznak `0x80` zmizí. Integrace proto při přepnutí na auto zapisuje
teplotu z rozvrhu.
Příklad z aplikace: `0x0002 = 02 21 26` = program 2, auto, 19 °C.

Dovolená: aplikace pošle v jednom rámci `0x000E` s termínem a `0x0002` s režimem `0x2d` (zapnout)
nebo `0x25` (vypnout; termín pošle zpět beze změny), program a teplota zůstanou:
`0x000E = 1a 0c 11 11 00 1a 0c 11 12 00 1e` + `0x0002 = 01 2d 2a` = 17. 12. 2026 17:00–18:00, 15 °C.
Časy se porovnávají s hodinami termostatu; aplikace je zapíše tak, jak je uživatel zadal, ale
zpětně je zobrazuje o posun časového pásma (+1 h) víc.

### Program (`0x000D`)

Odpověď: `[číslo][rozvrh 7 × 12 B][00][název 16 B]`.

Den (Po–Ne) má 6 párů `[čas][teplota × 2]`. Čas je v osminách hodiny (`0x28` = 5:00,
`0x98` = 19:00), nepoužité úseky termostat vyplní kopií předchozího. Název je v cp1250,
doplněný nulami nebo mezerami.

Příklad – pondělí „Hlavni program“ `00 28 28 2a 28 2a 28 2a 28 2a 98 28`:
0:00 20 °C, 5:00 21 °C, 19:00 20 °C (ověřeno proti aplikaci).

Zápis (rozvrh i přejmenování): aplikace pošle celý program jedním rámcem **bez obálky `7FFF`** –
`00 0D 00 66` + 102 B dat ve stejném tvaru jako odpověď. Termostat potvrdí také bez obálky:
`80 0D 40 66` + stejná data (v délce je navíc příznak `0x4000`). Příklad – přejmenování
programu 9 na „Program 009“:

```
000d 0066 09 402ea824a824a824a824a824 …(7 dní)… 00 50726f6772616d20303039 0000000000
```

Integrace zápis ověřila: stejná data dávají bajt po bajtu stejný rámec jako aplikace, změna
pondělí na 9:00 se v aplikaci projevila a vrácení obnovilo původní data.

### Nastavení

Nastavení mají za typ dvě ASCII písmena: zápis `4B54` („KT“), čtení `CB54`. Aplikace je při
otevření čte všechna jedním rámcem a zápis termostat potvrdí stejnou hodnotou
(`4B54=58` → `CB54=58`).

| Kód | Význam | Kódování | Zápis ověřen |
|---|---|---|---|
| `KT` | korekce teploty | (h − 100) / 10 °C, `0x57` = −1,3 | ✅ |
| `HS` | hystereze | h / 10 °C, `0x03` = 0,3 | ✅ |
| `HM` | minimální doba zapnutí kotle | minuty | ✅ |
| `LK` | zámek klávesnice | `A` / `N` | ✅ |
| `MI`, `MX` | rozsah nastavitelné teploty | °C × 2 (`0x14`, `0x32` = 10–25 °C) | ✅ |
| `RD`, `RM`, `RR` | datum údržby kotle | den, měsíc od 0, rok − 2000; aplikace je zapisuje jedním rámcem v tomto pořadí | ✅ |
| `JA` | jazyk? | `C` | – |
| `PZ` | brzký start (předčasné zapnutí) | `1` / `0` | ✅ |
| `LS` | sudý/lichý týden (program 8 v sudém, 9 v lichém týdnu) | `A` / `N` | ✅ |
| `LR`, `LE`, `TK` | hlídání teploty…? | `A` / `N` | – |
| `DR` | typ regulace; po změně termostat vrátí hysterezi `HS` na výchozí 0,5 °C | `H` hystereze, `D` PID, `P` PI | ✅ |
| `TC` | hlídání teploty | mezní teplota × 2 (`0x1e` = 15 °C), `0` = vypnuto | ✅ |
| `PM`, `PP`, `PI`, `UT`, `L\0` | nezmapováno | | – |

### Další hlavičky

Obrazovka „O zařízení“ se po tlačítku Aktualizovat ptá na síťové údaje rámci s jedinou položkou
bez obálky `7FFF`. Odpověď má typ s bitem `0x8000` a délku s příznakem `0x4000`. Aplikace posílá
dotazy přesně takto (část s bitem čtení, část bez) a integrace je kopíruje:

| Dotaz | Odpověď | Obsah |
|---|---|---|
| `3722 0000` | `B722` | MAC adresa, 6 B |
| `B781 0000` | `B781` | název Wi-Fi sítě jako text |
| `B77F 0000` | `B77F` | port, 16 bitů (big endian) |
| `3716 0000` | `B716` | `IP,maska,brána` jako text |

Stejně bez obálky chodí potvrzení zápisu programu (`800D`) a chybová odpověď `37DD`
(viz Rámec).

### Servisní režim

Servisní režim aplikace je chráněný servisním heslem. Při vstupu aplikace pošle položku `0x003C`
(4 B, nejspíš heslo; integrace ji nepoužívá a záznam ji skrývá). V servisním režimu aplikace
navíc ukáže typ regulace (`DR`), funkci regulace topení/chlazení, hlídání teploty (`TC`), kód zámku
klávesnice, nastavení času (NTP, časové pásmo, NTP server) a tovární reset. Zápis `DR` a `TC`
je obyčejný zápis nastavení; na `0x003C` termostat odpoví chybou `37DC`, servisní režim je tedy jen v aplikaci.
Aplikace posílá `0x003C` jako samostatný rámec bez obálky `7FFF`.

Nastavení času aplikace zapisuje do `0x0005` (pásmo a NTP server). Zaškrtávátko „Načítat čas
z internetu“ (příznak `0x20` v bajtu 7 stavu) aplikace při uložení nezapíše, takže ho z aplikace
vypnout nejde. Se zapnutým NTP termostat zápisy hodin `0x0007` ignoruje (z aplikace, která posílá
UTC, i z HA).

## Jak odposlouchávat aplikaci

Funkce se mapují tak, že se MQTT klientem (např. MQTT Explorer nebo knihovna `mqtt` v Node.js)
připojíte stejnými údaji jako integrace, odebíráte `PTWIFI/I/<uid6>` i `PTWIFI/O/<uid6>`
a v aplikaci měníte vždy jen jednu věc. Zprávy dekódujte z base64 a rozeberte podle popisu výše.

Při sdílení výsledků (issue, pull request) nikdy nezveřejňujte:

- e-mail, heslo, `authToken` ani `mqttPass`,
- `uniqueIdentifier` (je součástí názvu MQTT uživatele i témat),
- položku `0x002E` – vypadá jako klíč zařízení,
- odpovědi s hlavičkami `3716`, `B781` (IP adresa, SSID) a název termostatu, pokud prozrazuje, kde bydlíte.
