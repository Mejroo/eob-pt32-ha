# Změny

Verze se řídí [sémantickým verzováním](https://semver.org/lang/cs/), CHANGELOG vzniká
automaticky z [conventional commitů](CONTRIBUTING.md#commity). Dokud je integrace v betě (0.x),
může se mezi menšími verzemi změnit i chování entit.

## [0.8.3](https://github.com/Mejroo/eob-pt32-ha/compare/v0.8.2...v0.8.3) (2026-12-19)


### Opravy

* návrat na program (auto) zapíše teplotu z rozvrhu místo poslední ruční ([abe56b3](https://github.com/Mejroo/eob-pt32-ha/commit/abe56b30503dc945a35382cbd88852731f650c6e))

## [0.8.2](https://github.com/Mejroo/eob-pt32-ha/compare/v0.8.1...v0.8.2) (2026-12-18)


### Opravy

* skrýt servisní heslo poslané jako samostatný rámec v diagnostickém záznamu ([430148d](https://github.com/Mejroo/eob-pt32-ha/commit/430148d423764ef270d0b93940f90dbb5eba833e))

## [0.8.1](https://github.com/Mejroo/eob-pt32-ha/compare/v0.8.0...v0.8.1) (2026-12-18)


### Opravy

* prohozená IP adresa a Wi-Fi síť, načtení hystereze po změně typu regulace ([d22b722](https://github.com/Mejroo/eob-pt32-ha/commit/d22b722a12163d2fa835eed0887b78e492ec660e))

## [0.8.0](https://github.com/Mejroo/eob-pt32-ha/compare/v0.7.0...v0.8.0) (2026-12-18)


### Nové funkce

* síťové údaje termostatu (IP, MAC, Wi-Fi síť, port) ([9d1f43c](https://github.com/Mejroo/eob-pt32-ha/commit/9d1f43c54a3178fc1910b9dc93e74ee525010d66))
* typ regulace a hlídání teploty ze servisního režimu ([066b4ff](https://github.com/Mejroo/eob-pt32-ha/commit/066b4ff8c5c9c204f12667d31fa040738a0a3903))

## [0.7.0](https://github.com/Mejroo/eob-pt32-ha/compare/v0.6.0...v0.7.0) (2026-12-18)


### Nové funkce

* brzký start, sudý/lichý týden, rozsah teplot a datum údržby kotle ([bdb459a](https://github.com/Mejroo/eob-pt32-ha/commit/bdb459a32a6111a877f48be7261d8a69cf8ca016))
* úprava rozvrhu, přejmenování a kopírování programů ([3361edf](https://github.com/Mejroo/eob-pt32-ha/commit/3361edf063bc6a6ff1fe506774f4495646d06f78))

## [0.6.0](https://github.com/Mejroo/eob-pt32-ha/compare/v0.5.0...v0.6.0) (2026-12-17)


### Nové funkce

* režim dovolené (služby set_vacation a cancel_vacation, senzor Dovolená) ([40701f8](https://github.com/Mejroo/eob-pt32-ha/commit/40701f8a1f3a91f03fed791f3e34c6efe6dfc0a8))

## [0.5.0](https://github.com/Mejroo/eob-pt32-ha/compare/v0.4.1...v0.5.0) (2026-12-02)


### Nové funkce

* odchylka hodin termostatu a diagnostický záznam komunikace ([eb1ae78](https://github.com/Mejroo/eob-pt32-ha/commit/eb1ae78239ab965ab6d3076990b58eef388dc87d))
* vlastní ikona integrace pro Home Assistant a HACS ([5eb26d7](https://github.com/Mejroo/eob-pt32-ha/commit/5eb26d7a53f53054c00c0d422ef47f6a8ebf48f2))


### Opravy

* hodiny provozu kotle se dekódují jako stovky a jednotky ([29d6ff6](https://github.com/Mejroo/eob-pt32-ha/commit/29d6ff606fd057a8b367af78318f3060dc79451f))
* krátký výpadek spojení s cloudem už nevypíná entity ([dcb0590](https://github.com/Mejroo/eob-pt32-ha/commit/dcb059030a7f7723869b1e2624ee4a129dd9e146))
* termostat používá native vlastnosti teploty z HA 2026.12 ([dd89ce1](https://github.com/Mejroo/eob-pt32-ha/commit/dd89ce173c683f7c208612618c953f3b214f5919))

## [0.4.1](https://github.com/Mejroo/eob-pt32-ha/compare/v0.4.0...v0.4.1) (2026-11-03)


### Opravy

* stav entit se při pravidelném dotazu zapisoval mimo event loop ([bd0a152](https://github.com/Mejroo/eob-pt32-ha/commit/bd0a152291d746364dcfd03895caa2b304d3e949))

## [0.4.0] – 2026-11-03

### Přidáno
- Nastavení termostatu: **Korekce teploty**, **Hystereze**, **Minimální doba zapnutí** (number)
  a **Zámek klávesnice** (switch). Zapisují se jen hodnoty ověřené odposlechem aplikace.
- Potvrzení zápisu: integrace čeká na odpověď termostatu a zápis až dvakrát zopakuje;
  nepotvrzený zápis se v HA ohlásí jako chyba.
- Týdenní rozvrh aktivního programu v atributech entity **Program** (Po–Ne).
- Diagnostika: **Spojení**, **Naposledy viděn**, **Firmware**, **Údržba kotle**.
- Rozsah nastavitelné teploty se bere z termostatu (např. 10–25 °C).
- Hodiny termostatu se nastavují na čas HA stejně jako to dělá aplikace.

### Změněno
- Entity jsou nedostupné, když termostat 3 minuty neodpoví (dřív jen při ztrátě MQTT).

## [0.3.0] – 2026-11-02

### Přidáno
- Výběr programu (**Program**, 9 programů s názvy z termostatu).
- **Hodiny provozu kotle**.
- Název termostatu se jednou za hodinu převezme z účtu (přejmenování v aplikaci).

### Opraveno
- Zápis teploty a režimu zachová aktivní program.

## [0.2.0] – 2026-11-02

### Přidáno
- Teplota s desetinami, režim **Vypnuto**, režim **Manuál** a binární senzor **Kotel**.

## [0.1.0] – 2026-11-02

- První verze: entita climate přes cloud Elektrobock (REST + MQTT přes WebSocket).
