# Crypto Futures Bot

Алгоритмический бот для анализа и тестирования USDT perpetual futures на Bybit.

## Текущий этап

**Engine consolidation update (2026-12-06):** the legacy float engine is no longer a runtime path: it is not exported from the package root and an AST-based pytest guard rejects static imports from src/ and tools/. The guard covers absolute, package and relative import forms; dynamic imports/reflection are outside its scope. The source audit also exposed and repaired invalid Python statement boundaries in `src/market_data/bitunix_history_cli.py`. On PR head `cc630d6661b05ea2a19c677f2e138676938ce1db`, both CI workflows passed 697 tests each (runs `47677486438` and `47677486444`). The module remains only as an explicit compatibility-test reference. A controlled synthetic one-trade comparison reconciles entry/exit events and the Decimal ledger under zero-fee and 0.00055 taker-fee cases. An additional matched fixture covers 10 bps adverse execution adjustment (represented as fixed spread, not independently calibrated market spread), 0.00055 taker fee and one boundary Funding event. Both comparisons use full fills, zero impact, synthetic Mark=Last and no liquidation; this is not full historical or production-cost parity. The obsolete Last-only bundle parser and one-minute Mark Price Funding proxy adapter were removed. Both legacy CLIs fail closed and the six-dataset workflow is disabled. CI on commit 21077099bb3b8565e1f6f0d7d767ca8a05c9912a: 696 Python tests and 696 unit tests passed. The AST guard hardening and Bitunix CLI syntax repair passed 697 Python tests and 697 unit tests on PR head cc630d6661b05ea2a19c677f2e138676938ce1db (runs 47677486438 and 47677486444); the follow-up remains in draft PR #8. The post-dynamic-stop Stage 9.3 semantic regression passed 1,000/1,000 paths with the approved semantic SHA; functional runtime consolidation is complete; physical deletion of the legacy reference remains separately gated.

**Stage 9.4 — H1 REJECTED; H2 IMPLEMENTED, NOT EVALUATED (2026-12-06).** The corrected half-open Validation v2 completed 559 trades: net return **−73.13%**, net expectancy **−13.08 USDT/trade**, net profit factor **0.421**, max drawdown **74.06%**. All six walk-forward folds were negative (**0/6 positive**, required ≥5/6). H1 is recorded as rejected in [catalogue](research-results/hypotheses/H1-v1.json); full report: [Validation v2](research-results/validation/stage-9.4-h1-validation-v2.json), Actions artifact ID `15994080297`. The full Validation and all six folds were repeated byte-for-byte. Validation v1 is retained but superseded because it included the Funding event at the exclusive Validation/Test boundary; v2 excludes all events at or after `evaluation_end_ms`. **Final Test remains unopened.** No H1 tuning, cost-stress sweep or final-Test bootstrap was run. Python tests and unit tests passed **651 each** on commit `7fe3b90bec551d7054f9c9b02c90c4b8de6a16bf` after the exclusive-Funding-boundary regression was added. Stage 9.3 shared-sizing semantic rerun passed: 1,000/1,000 Random Entry paths, zero failures, and the original semantic SHA-256.  Все три контрольные модели рассчитаны на frozen dataset V1: NO_TRADE — 10 000 USDT, 0%; Buy & Hold — net −55,71%, max drawdown 67,26%, final equity 4 429,03 USDT (spot-like descriptive benchmark); Random Entry — 1 000/1 000 путей завершены, 0 ошибок, 1 000 уникальных timestamp на путь. Средняя net return Random Entry −93,04986%, медиана −93,13628%; средняя final equity 695,01399 USDT; средняя max drawdown 93,11817%; средний net expectancy −9,79705 USDT на завершённую сделку. Полный результат — [отчёт v2](research-results/baselines/stage-9.3-control-baselines.v2.json), подробный gzip хранится в GitHub Actions Artifact ID `15990147388` (90 дней, до 2027-03-06). Workflow run #42 (`47653799523`) завершился успешно; расчёт занял около 13 мин 43 сек. Код расчёта: `d4c04a4e7ea58d7da7890245f764c91908683ef3`. Архив данных SHA-256 `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`; Random Entry config SHA-256 `6cac3839766a886aa8a191de3ea2f4afea983fc34aa20e48b7e5798be87afdd7`; semantic SHA-256 всех 1 000 path records `ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73` (исключено только поле provenance `code_revision`); raw gzip SHA-256 `902d6ccb4b5781769ff91517884c82e27d92d5c3f705a2ab6970b508c9e92edd`, 158 624 403 байта. Старый и новый отчёты отличаются только code revision, raw gzip checksum/size и добавленными полями semantic checksum; содержимое всех торговых решений, fills, событий, финансовых метрик и контрольных результатов совпало. Независимая потоковая проверка подтвердила 1 000 записей и тот же semantic SHA; ZIP и gzip integrity checks прошли. Python tests: 632 passed; Python unit tests: 632 passed; Pages build: success. Stage 9.3 закрыт. План Stage 9 зафиксирован в Protocol 0.2.0 (одобрен пользователем 2026-12-06): Train `[2024-12-06, 2025-12-06)` — 365 дней; Validation `[2025-12-06, 2026-06-06)` — 182 дня; Test `[2026-06-06, 2026-12-06)` — 183 дня; все интервалы UTC и полуоткрытые. Validation разделена на шесть месячных walk-forward folds с расширяющейся причинной историей. Для финального Test зафиксирован Moving Block Bootstrap: блок 7 календарных дней, 10 000 повторений, seed `20261206`, percentile 95% CI. Первый Validation v1 superseded: он включил Funding event на исключительной границе Validation/Test. Его метрики не являются decision-grade; corrected v2 проходит повторный расчёт. Финальный Test не открывался.

**Завершённая базовая модель Stage 8.6:** единый runner `src/backtesting/lifecycle_simulation.py` реализует моделируемый жизненный цикл позиции с частичными входами/выходами, Mark Price risk/liquidation checks, арбитражем SL/TP, liquidation IOC / Bankruptcy Price takeover, явным funding и Decimal ledger replay. Stage 8.6 закрыт и объединён в `main` (PR #3, merge commit `10ddbcff685a972d64f4e323af9b94807d37678d`).

Оба Python workflow прошли на PR implementation history (548 тестов каждый); post-merge проверки `build`, `test`, `unit-tests`, GitHub Pages `deploy` и build-status report прошли на merge commit Stage 8.6. Документация Stage 8.6 обновлена PR #4 и PR #5.

**Ограничения:** Bybit V5 BTCUSDT USDT linear, Isolated / One-Way. Mark Price используется для маржи и ликвидации, Last Price — для моделируемых исполнений. 1m refinement уточняет порядок событий только до минутных OHLC; tick-level chronology не восстанавливается. Нет Cross Margin, Hedge Mode, private account reconciliation и live order execution. Legacy float-based `engine.py` не заменён. Stage 8.6 не подтверждает прибыльность стратегии.

**Stage 9.0 закрыт:** 730-дневная историческая база прошла семантический аудит качества данных с документированными ограничениями. Все пять наборов полны и согласованы; 70 080 свечей Last/Mark 15m, 17 520 свечей Last/Mark 1h и 2 190 Funding-событий. Исторические изменения Funding interval и Risk Limit по текущим снимкам не доказаны. Подробный результат и SHA-256: [Stage 9.0 audit](docs/futures-core/audit-findings.md#stage-90--730-day-bundle-audit-2026-12-06). **Stage 9.1 закрыт:** пользователь утвердил H1 и отдельную гипотезу H2 (Donchian breakout + volume confirmation) с поправкой Bonferroni для двух кандидатов. H2 реализована в `src/backtesting/h2_strategy.py` и `src/backtesting/h2_backtest.py`; оба Python CI workflow прошли 662 теста на commit `d630823e650f31d08e9df821c97f0ac3d3ab0755`. Исторический H2 backtest и Validation не запускались. Утверждение и реализация гипотезы не подтверждают прибыльность.

Paper trading возможен только после закрытия Stage 9 и отдельного решения пользователя. Testnet и live execution также требуют отдельных явных решений и допусков; положительный backtest сам по себе не является разрешением на исполнение.

**Engine consolidation update (2026-12-06):** Legacy EMA/ATR signals have been extracted into a Decimal-only signal module and checked against the legacy engine's accepted entry timestamps/directions, including its one-position-at-a-time veto. Dynamic ATR Stop Loss support is integrated into the unified Decimal lifecycle and re-anchors after partial-entry VWAP changes. The tests include a controlled one-trade event/ledger comparison: entry/exit timestamps and prices, quantity, realized PnL, fees, funding and final balance match. It deliberately reuses the legacy-sized quantity and sets fees/funding to zero, so it does not compare sizing, cost sensitivity, divergent Last/Mark behavior or historical portfolio performance. The committed Stage 9.3 Random Entry report predates the dynamic-stop lifecycle change; its semantic checksum is a historical reference, not post-change regression evidence. The post-change Stage 9.3 rerun remains pending (run `47673337441` in progress; redundant run `47674664972` cancelled). Latest verification commit `221222fbd8ebef82c6688b71d3b9bd31f971e173` passed **693 Python tests** and **693 unit tests** (runs `47675054118`, `47675054174`). The legacy float engine is retained only as a parity-test reference. The single-dataset CLI and six-dataset CLI now fail closed, and the six-dataset GitHub Actions workflow is explicitly disabled because its data contract lacks paired Mark OHLC and complete Funding/instrument/risk metadata. Full consolidation is still open; do not substitute Last for Mark.

## Основная биржа и инструменты

- Биржа: Bybit.
- API: V5, категория `linear` (USDT perpetual).
- Инструменты: `BTCUSDT`, `ETHUSDT`, `SOLUSDT`.
- Таймфреймы: `15m`, `1h`.
- Направления будущей стратегии: LONG и SHORT.
- Рыночные данные: публичные REST endpoints; API-ключи для загрузки свечей не нужны.

Официальная документация:
- V5 API: https://bybit-exchange.github.io/docs/v5/intro
- Historical Kline: https://bybit-exchange.github.io/docs/v5/market/kline
- Tickers: https://bybit-exchange.github.io/docs/v5/market/tickers
- Instruments Info: https://bybit-exchange.github.io/docs/v5/market/instrument
- Rate limits: https://bybit-exchange.github.io/docs/v5/rate-limit

## Актуальная последовательность разработки

1. **Stage 8.6 — закрыт.** Единый Decimal lifecycle runner интегрирован в `main`; synthetic и real-history LONG/SHORT сценарии проходят через него. Ограничения модели зафиксированы выше.
2. **Stage 9.0 — закрыт.** 730-дневная база прошла проверку покрытия, дублей, синхронизации Last/Mark, Decimal-агрегации и SHA-256. Ограничения исторических Funding interval и Risk Limit зафиксированы.
3. **Stage 9.1 — закрыт.** H1 и H2 утверждены; H2 зарегистрирована с Bonferroni-коррекцией и реализована, но не оценивалась на историческом датасете. [H1 спецификация](docs/futures-core/stage-9.1-hypothesis-spec.md), [H2 спецификация](docs/futures-core/stage-9.1-h2-hypothesis-proposal.md).
4. **Stage 9.2 — закрыт.** Эталонный датасет V1 закреплён в [reference record](research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json): точный UTC диапазон, ZIP SHA-256, Git blob SHA, bundle manifest и payload hashes.
5. **Stage 9.3 — закрыт и повторно подтверждён после shared sizing extraction.** Run #52 завершил 1 000/1 000 Random Entry путей без ошибок; archive/config SHA и semantic path SHA совпали с эталоном. Все Random Entry/lifecycle/ledger/fill/data dependencies byte-identical относительно проверенного source revision. См. [отчёт v2](research-results/baselines/stage-9.3-control-baselines.v2.json) и [спецификацию](docs/futures-core/stage-9.3-baseline-spec.md).

6. **Stage 9.4 — реализация и corrected Validation завершены; H1 отклонена.** Отчёт v2 исключает Funding на exclusive end и повторён byte-for-byte. Net expectancy −13,08 USDT/trade; 0/6 положительных folds.
7. **Stage 9.5–9.6 — Validation/walk-forward выполнены; финальный Test не открыт.** H1 не прошла pre-registered устойчивость. Test остаётся нетронутым.
8. **Stage 9.7–9.9 — не запускались для H1.** Базовый corrected Validation отрицателен; стресс-проверки и bootstrap финального Test не проводились.
9. **Stage 9.10 — H1 v1 отклонена; H2 v1 реализована, но не оценивалась.** Stage 9 в целом не закрыт: ни одна гипотеза не прошла полный исследовательский протокол.

Testnet и live execution не входят в текущий этап и требуют отдельных явных решений и допусков. Ни один этап не предполагает гарантированной доходности.

## Установка и запуск

1. Установить зависимости: `pip install -r requirements.txt`.
2. При необходимости скопировать `.env.example` в `.env`.
3. Запустить снимок рынка: `python main.py`.
4. Запустить тесты: `pytest -q`.

Настройки:
- `BYBIT_BASE_URL=https://api.bybit.com`
- `TRADING_MODE=signals`
- `ENABLE_LIVE_TRADING=false`

## Загрузка исследовательских ZIP-архивов

После скачивания bundle с сайта загрузи ZIP в [research-results/inbox/](research-results/inbox/README.md) и сделай commit в `main`. GitHub Actions автоматически проверит целостность архива, SHA-256, покрытие свечей, дубли, синхронизацию Last/Mark, точную Decimal-агрегацию 15m→1h, Funding и текущие snapshots. JSON-отчёт появится в `research-results/reports/`. После этого напиши в ChatGPT: **«Загрузил»**.

Подробный порядок и ограничения: [Research results intake](docs/futures-core/research-results-ingestion.md). Различай `INTAKE_OK` (архив безопасен и читается) и `stage_9_0_audit.status` (семантическое качество рынка). Загружай каждый архив под новым именем. GitHub web upload имеет ограничения размера, а ZIP в Git увеличивают историю репозитория.

## Исторические данные

Загрузчик принимает полуоткрытый UTC-интервал `[start, end)`. Обе границы должны быть выровнены по выбранному таймфрейму.

Пример:

```bash
python -m src.market_data.history_cli \
  --start 2026-11-01T00:00:00Z \
  --end 2026-12-01T00:00:00Z
```

Явный выбор инструментов и таймфреймов:

```bash
python -m src.market_data.history_cli \
  --start 2026-11-01T00:00:00Z \
  --end 2026-12-01T00:00:00Z \
  --symbols BTCUSDT ETHUSDT SOLUSDT \
  --intervals 15m 1h
```

Файлы записываются в `data/market_history/`:
- основной CSV — свечи, полученные непосредственно из официального Bybit V5 API и прошедшие структурные проверки;
- `*_quarantine.csv` — свечи с некорректным OHLC, отрицательными объёмами или неверным выравниванием времени;
- `*_unverified.csv` — данные без подтверждённого статуса источника.

Структурная проверка каждой свечи:
- `high >= max(open, close)`;
- `low <= min(open, close)`;
- `high >= low`;
- объёмы неотрицательные;
- время открытия выровнено по интервалу.

Пагинация Bybit выполняется назад по времени: API возвращает строки в обратном порядке, максимум 1000 свечей за запрос. Загрузчик использует `category=linear`, отображает 15m как `15`, 1h как `60`, дедуплицирует записи по времени открытия и проверяет пропуски.

Bybit указывает, что `closePrice` незакрытой свечи является последней торгуемой ценой. Поэтому для исторического аудита диапазон должен заканчиваться на границе уже закрытой свечи. Наличие ответа HTTP 200 само по себе не доказывает полноту истории.

### Исторические Mark Price для модели ликвидации

Mark Price BTCUSDT загружается отдельно от Last Price. Набор сохраняется в `data/mark_price/` и не смешивается с обычными OHLC/объёмными CSV.

Пример загрузки закрытых свечей за ноябрь 2026 года:

```bash
python -m src.market_data.mark_price_cli \
  --start 2026-11-01T00:00:00Z \
  --end 2026-12-01T00:00:00Z \
  --interval 15m
```

Для часового интервала укажи `--interval 1h`. Диапазон задаётся как полуоткрытый UTC-интервал `[start, end)`; обе границы должны быть выровнены по интервалу, а `end` не может выходить за последнюю закрытую свечу.

На каждый набор создаются:
- `BTCUSDT_<interval>_mark_price.csv` — только Mark Price OHLC, без выдуманных объёмов;
- `BTCUSDT_<interval>_mark_price.manifest.json` — источник, endpoint/API, диапазон, время получения, версия кода, количество строк, отчёт качества и SHA-256 CSV.

Сохранение отклоняется, если обнаружены пропуски, дубли, конфликтующие дубли, невалидный OHLC, неверное выравнивание или выход за запрошенный диапазон. Manifest подтверждает происхождение ответа от официального API и прохождение локальных проверок, но не гарантирует безошибочность исторической базы биржи. Сами файлы находятся в `.gitignore` и не должны попадать в Git.

### Единый исторический пакет Last Price + Mark Price + Funding

Для подготовки входных данных Stage 8 используется отдельный read-only загрузчик:

```bash
python -m src.market_data.bybit_history_bundle \
  --start 2026-09-06T14:00:00Z \
  --end 2026-12-05T14:00:00Z
```

Команда загружает BTCUSDT `category=linear` за единый UTC-интервал `[start, end)`:
- Last Price OHLCV на 15m и 1h через `/v5/market/kline`;
- Mark Price OHLC на 15m и 1h через `/v5/market/mark-price-kline`;
- отдельные Funding Rate события через `/v5/market/funding/history`.

Выход: четыре независимых CSV для Last/Mark Price, один `BTCUSDT_funding_rate.csv` и общий `BTCUSDT_history_bundle.manifest.json` с диапазоном, количеством строк, отчётами качества и SHA-256 каждого CSV. Last и Mark Price не объединяются в одну ценовую серию. Funding остаётся набором settlement events и не интерполируется по свечам.

Загрузчик отклоняет неполные свечные ряды, несовпадение временных сеток Last/Mark, расхождение 1h OHLCV с агрегацией четырёх 15m свечей, некорректный OHLC/объёмы, конфликтующие дубли и отсутствующие ожидаемые funding timestamps. Funding endpoint ограничен 200 событиями на ответ; полные страницы рекурсивно разбиваются на более узкие временные окна. Текущий `fundingInterval` из instrument metadata используется только как проверка расписания: исторические изменения funding interval без исторических снимков инструмента доказать нельзя. Это ограничение записывается в manifest.

Сами выгруженные данные хранятся локально в `data/bybit_history/` и не должны попадать в Git. Успешные офлайн-тесты подтверждают парсер/валидатор, но не закрывают пункт: необходима фактическая выгрузка и проверка её manifest и CSV.

## Браузерная загрузка и общая ссылка

Для работы с iPhone доступен браузерный загрузчик в `docs/market-data-downloader/`. Он получает шесть наборов напрямую из публичного Bybit V5 API: BTCUSDT, ETHUSDT и SOLUSDT на 15m и 1h.

После загрузки всех шести наборов браузер автоматически отправляет CSV и отчёты качества в Cloudflare Worker. Сервис сохраняет один JSON-пакет в Workers KV и возвращает общедоступную ссылку, действующую 30 дней. Каждый набор при этом остаётся доступен отдельно в интерфейсе для просмотра и скачивания.

- В общий пакет входят исходные строки всех свечей с полями качества и отдельные quarantine CSV.
- В ссылке находятся только публичные рыночные данные; API-ключи и учётные данные не передаются.
- Любой человек, получивший ссылку, может прочитать данные. Не публикуй ссылку там, где это нежелательно.
- После 30 дней запись автоматически истекает.
- Workers KV используется в пределах бесплатных лимитов Cloudflare; превышение лимитов может остановить создание новых ссылок.

Исходный код сервиса: `cloudflare/market-data-share/worker.js`.

## Legacy-бэктестер (ранний прототип, не Stage 9 baseline)

**Не запускать для исследований.** Однопарный CLI намеренно отключён и
завершается явным сообщением до выполнения расчётов. Он не импортирует
float-based `engine.py` и не является поддерживаемым интерфейсом.

Workflow **Six-dataset backtest** также отключён; его CLI fail-closed. Его
старый пакет содержит Last Price OHLCV для BTC/ETH/SOL и не содержит полного
парного Mark Price OHLC, явных Funding events и актуального risk metadata
contract, необходимых унифицированному Decimal lifecycle. Артефакты старого
workflow не являются decision-grade и не должны использоваться в Stage 9.


Исторические параметры раннего прототипа (справочно; сейчас не исполняются):
- пересечение EMA 20/50;
- сигнал после закрытия свечи, вход не раньше открытия следующей;
- ATR(14) × 2 для стоп-дистанции и цель 2R;
- риск-бюджет 0,5% капитала на сделку, ограничение номинала плечом до 3x;
- предварительные комиссия 0,055% и проскальзывание 0,02% на сторону.

Старый JSON-отчёт и CLI-параметры не являются активным интерфейсом. Для
Stage 9 используются только зарегистрированные Validation runners и
унифицированный Decimal lifecycle.

### Six-dataset workflow — заблокирован для Stage 9

Не запускай workflow **Six-dataset backtest** и не используй его артефакты
для оценки стратегий. Входной пакет содержит только Last Price OHLCV по
BTC/ETH/SOL; полного парного Mark Price OHLC, Funding events и актуальных
risk metadata для унифицированного lifecycle в нём нет. Миграция workflow
возможна только после изменения и независимой проверки его data contract.

Описанные выше EMA/ATR-параметры — исторический legacy-прототип, не H1 из
Stage 9.1 и не валидированная гипотеза. Его старые комиссии, проскальзывание,
плечо и float-based execution не сопоставимы с замороженной Stage 9 моделью.


## Независимый аудит

Bybit — единственный основной источник. OKX USDT-SWAP и Binance USD-M используются только как независимые диагностические источники.

Запуск:

```bash
python -m src.market_data.audit_cli \
  --start 2026-11-01T00:00:00Z \
  --end 2026-12-01T00:00:00Z
```

Отчёт создаётся в `data/quality_audit/report.json` и содержит:
- число полученных свечей;
- OHLC-нарушения и отрицательные объёмы;
- пропущенные и неправильно выровненные временные метки;
- покрытие общих временных меток между источниками;
- статистику различий цен закрытия.

Цены разных бирж не обязаны совпадать. Данные OKX и Binance нельзя смешивать с Bybit, использовать для заполнения пропусков или для исправления свечей Bybit. Сравнение подтверждает лишь согласованность по времени и даёт диагностический ориентир, а не доказывает идентичность рынков.

Статус `valid` означает, что свеча получена из настроенного официального API Bybit и прошла структурные проверки. Это не является гарантией отсутствия ошибок на стороне биржи. Перед бэктестированием нужно проверить реальный 30-дневный отчёт и сохранить исходные артефакты.

## Доступность API и география

Bybit публикует ограничения по странам и регионам отдельно от технической доступности API. В актуальном перечне исключённых юрисдикций Россия не указана, однако доступность услуг зависит от KYC, гражданства, санкционных ограничений, региона и конкретного продукта. Допуск к USDT Perpetual необходимо подтвердить непосредственно в своём аккаунте.

В документации Bybit также указано, что запросы к API с IP-адресов США или материкового Китая могут получать HTTP 403. Поэтому GitHub-hosted runner, расположенный в США, может не подойти для реального API-аудита, даже если аккаунт пользователя зарегистрирован в другой стране. Не следует обходить географические ограничения с помощью VPN или ложных данных. Для полноценного теста нужен запуск из поддерживаемой юрисдикции и в соответствии с правилами биржи.

Ссылки:
- Ограниченные страны и регионы: https://www.bybit.com/ru-RU/help-center/article/Service-Restricted-Countries
- Требования к USDT Perpetual: https://www.bybit.com/en/help-center/article/FAQ-USDT-Perpetual-and-Expiry-Contracts
- API Integration Guidance: https://bybit-exchange.github.io/docs/v5/guide

## Безопасность

- Не добавлять API-ключи, пароли и токены в Git.
- Для будущей торговли создать отдельный API-ключ без права вывода средств.
- Хранить секреты только в защищённом хранилище переменных окружения.
- Реальное исполнение ордеров не включать до завершения бэктестирования и paper trading.
- До реализации торгового API не отправлять приватные запросы и ордера.


## Bitunix USDT-M historical data (additional source)

Bitunix history is downloaded separately from the existing Bybit pipeline. This command uses only the public market-data endpoint; no API keys, private endpoints, or order placement are involved. Live trading remains disabled.

```bash
python -m src.market_data.bitunix_history_cli \
  --start 2026-11-01T00:00:00Z \
  --end 2026-12-01T00:00:00Z \
  --symbols BTCUSDT ETHUSDT SOLUSDT \
  --intervals 15m 1h
```

Output: `data/bitunix_history/{SYMBOL}_{INTERVAL}.csv`, with columns `timestamp` (ISO-8601 UTC, Z), `timestamp_ms`, `symbol`, `interval`, `open`, `high`, `low`, `close`, `base_volume`, `quote_volume`, `ohlc_valid`, `quality_status`. The data directory is local and ignored by Git. Structurally valid rows from the official Bitunix endpoint are written to the primary CSV; invalid OHLC/volume/alignment rows are isolated in a `*_quarantine.csv` file. The CLI reports missing timestamps separately.

The public USDT-M endpoint is `GET https://fapi.bitunix.com/api/v1/futures/market/kline`. Parameters used: `symbol`, `interval`, `endTime` (exclusive candle-open timestamp in milliseconds), `limit` (maximum 200), and `type=LAST_PRICE`. Response rows contain string OHLC/volume fields and `time` (candle open in milliseconds). Only closed candles are returned. The official endpoint page states a rate limit of 10 requests/second/IP; the downloader defaults to 0.12 seconds between pages (about 8.3 requests/second), retries transient HTTP failures with exponential backoff, filters to the requested half-open interval, deduplicates by candle open time, and sorts ascending.

**Historical-depth limitation:** the official K-line page and its 2026-10-27 change log document backward pagination by exclusive `endTime` + `limit`, but do not specify a guaranteed maximum lookback/retention period. The downloader does not claim complete deep history. Review missing timestamps for every downloaded range before using it in a backtest. An empty page terminates pagination.

Official references:
- https://www.bitunix.com/api-docs/futures/market/get_kline
- https://www.bitunix.com/api-docs/futures/log/change_log.html
- https://www.bitunix.com/api-docs/futures/common/introduction.html

Run focused tests: `pytest -q tests/test_bitunix_history.py`. Full suite: `pytest -q`.


## Инструкции для AI-разработки

Перед изменением Python-кода агент обязан прочитать [AGENTS.md](AGENTS.md), [docs/agent.md](docs/agent.md) и подходящие инструкции из [docs/agent-skill/](docs/agent-skill/README.md). Проект использует Python 3.11+ (CI — Python 3.12), pytest и зависимости из `requirements.txt`. Основные финансовые вычисления выполняются через `Decimal`; Bybit API-адаптеры остаются read-only. Порядок разработки и ограничения по марже/ликвидации определены в этих документах.


### Проверка реальной Mark Price выгрузки через GitHub Actions

Для проверки именно реального ответа Bybit (а не моков в pytest) добавлен ручной workflow **Real Bybit Mark Price history check**:

1. Открой вкладку **Actions** репозитория.
2. Выбери **Real Bybit Mark Price history check** и нажми **Run workflow**.
3. Оставь диапазон по умолчанию 2026-11-01T00:00:00Z — 2026-12-01T00:00:00Z либо задай другой закрытый UTC-диапазон, выровненный одновременно по 15m и 1h.
4. Запусти workflow. Он запросит публичный Bybit V5 Mark Price endpoint для BTCUSDT на 15m и 1h, проверит полноту, сохранит CSV и manifest.
5. После завершения открой артефакт **bybit-btcusdt-mark-price-history**. Внутри должны быть два CSV и два manifest-файла.

Workflow не использует API-ключи, приватные endpoints или торговые операции. GitHub-hosted runner может получить HTTP 403 из-за географии своего IP; это считается ограничением среды, а не успешной проверкой. Не обходи геоблокировки. При ошибке нужно сохранить лог запуска и выбрать разрешённую среду выполнения.


**Результат первой попытки (2026-12-05):** GitHub Actions runner в AWS `us-west-2` получил HTTP 403 от публичного Bybit API на первом запросе Mark Price 15m. Данные не скачаны, артефакт не создан; запрос 1h не выполнялся. Повторять тот же workflow на аналогичном GitHub-hosted runner бессмысленно. Это сетевое/географическое ограничение среды, а не проверка качества данных. Не обходи ограничения Bybit.


### Результат проверки реальной Mark Price истории (2026-12-05)

Проверен пользовательский пакет BTCUSDT Mark Price за 90 дней: 15m — 8 640/8 640 свечей, 1h — 2 160/2 160. Пропусков, дублей, невалидных OHLC и ошибок временных границ не обнаружено. SHA-256 CSV совпадает с manifest. Все 2 160 часовых OHLC-свечей точно совпали с агрегацией четырёх соответствующих 15m-свечей. Подробные результаты и ограничения происхождения данных записаны в [docs/futures-core/audit-findings.md](docs/futures-core/audit-findings.md).

Это закрывает проверку полноты и качества предоставленного исторического Mark Price набора, но не означает, что Mark Price уже подключён к бэктестеру или модели ликвидации. Share хранится в Workers KV 30 дней; хеш подтверждает целостность CSV, но не является криптографической подписью исходного ответа Bybit.



### BTCUSDT Risk Limit tiers (2026-12-05)

Проверен успешный ответ Bybit V5 `GET /v5/market/risk-limit?category=linear&symbol=BTCUSDT`: 35 ступеней, лимиты позиции от 300 000 до 1 200 000 000 USDT. Ставки `maintenanceMargin` и `initialMargin` в API уже заданы долями: например, `0.005` = 0,5%; делить их ещё на 100 нельзя. Пустой `mmDeduction` допустим только у первой ступени и нормализуется в ноль. Все 34 последующие deduction проверяются по рекуррентной формуле Bybit.

В исходном парсере обнаружена и исправлена ошибка масштаба ставок (в 100 раз) и обработка пустого deduction первой ступени. Тест использует полный 35-ступенчатый снимок и точные Decimal-значения. Это пока проверка/нормализация входных параметров, а не законченный расчёт маржи или ликвидации. Официальные материалы: https://bybit-exchange.github.io/docs/v5/market/risk-limit и https://www.bybit.com/en/help-center/article/Maintenance-Margin-USDT-Contract.

### BTCUSDT instrument metadata snapshot (2026-12-05)

Проверен реальный ответ Bybit V5 `GET /v5/market/instruments-info?category=linear&symbol=BTCUSDT` (`retCode=0`, серверное время `2026-12-05T14:13:19.453Z`). Парсер сохраняет в типизированной модели:

- контракт `LinearPerpetual`, статус `Trading`, BTC / USDT / USDT;
- tick size `0.10`, диапазон цены `0.10–1999999.80`;
- qty step и min qty `0.001`, max limit qty `1500.000`, max market qty `150.000`, min notional `5` USDT;
- leverage `1–150`, step `0.01`;
- funding interval `480` минут и instrument funding bounds `-0.00333…0.00333`.

Значения — timestamped snapshot, а не постоянные константы. Перед каждым воспроизводимым экспериментом их нужно обновлять и сохранять вместе с параметрами эксперимента. Тест использует точный fixture предоставленного ответа и проверяет Decimal-парсинг всех полей.

**Этап 2 — получение и проверка метаданных BTCUSDT — закрыт для snapshot от 2026-12-05.** Для Stage 3 реализованы Decimal-расчёты Initial / Maintenance Margin по Risk Limit tiers; Stage 4 — теоретическая Isolated liquidation price — также реализован и покрыт тестами. Эти расчёты ограничены задокументированной моделью Isolated / One-Way и не являются реальным исполнением ликвидации. Официальный контракт метаданных: https://bybit-exchange.github.io/docs/v5/market/instrument.


### Isolated margin calculation core (Stage 3 — implemented and tested)

A pure Decimal calculation module now implements position-level Initial
Margin and Maintenance Margin for the declared Bybit BTCUSDT Isolated
Margin + One-Way model. It uses Mark Price notional for Risk Limit tier
selection and MM, entry notional for IM and estimated closing taker fee,
and rejects leverage above the selected tier maximum. The user's displayed
standard-crypto futures rates are maker 0.036% and taker 0.1%; the estimated
closing-fee reserve uses taker as specified by Bybit's position-margin
formulas. See `docs/futures-core/architecture.md` for formulas and scope.

This is not a liquidation model and is not integrated into the legacy baseline
backtester. The Stage 3 formula and tier-boundary tests are implemented; the
current assumptions and limitations are recorded in the architecture and audit documents.


### Isolated Initial Margin basis correction (2026-12-05)

For Bybit USDT/USDC Isolated Margin, Position IM remains based on Entry Price, while Position MM and Risk Limit tier selection use Mark Price. The estimated closing taker fee is calculated from Entry Price with a direction-specific factor. The generic Initial Margin article must not override this margin-mode-specific rule. Source: https://www.bybit.com/en/help-center/article/Understanding-the-Adjustment-and-Impact-of-the-New-Margin-Calculation.


### Full 35-tier Risk Limit regression tests

`tests/test_risk_limit_35_tiers.py` contains all 35 BTCUSDT Risk Limit rows
from the user-provided Bybit V5 snapshot dated 2026-12-05. It checks tier
selection boundaries, every transition, `mmDeduction` recurrence,
maintenance-margin continuity, IM/MM calculations for every tier, leverage
ceilings, and the maximum risk-limit rejection. Refresh the snapshot before
using it in future experiments.


### Isolated liquidation price (Stage 4 — implemented and tested)

A separate pure Decimal module, `src/backtesting/isolated_liquidation.py`,
implements Bybit's isolated USDT LONG/SHORT liquidation-price equations.
The current Risk Limit tier is selected by `quantity × current Mark Price`.
The LP calculation then resolves the tier circularity using the approved
self-consistency inference: the tier's candidate LP is valid only when
`quantity × LP` falls inside that same tier's Risk Limit interval.

Assumptions: Isolated Margin, One-Way, fixed leverage, Auto Add Margin off,
no open orders, and extra margin added = 0 USDT. Open-order MM is not
modeled. The LP is theoretical and is not rounded to tick size; it is not
bankruptcy price or an actual liquidation fill. Estimated close taker fee
remains included in the separate IM/MM calculation.

The BTCUSDT 2026-12-05 tier-2 snapshot uses MMR 0.5% and deduction 510 USDT.
Generic 2.5% / 500 USDT examples in Bybit's MM article are illustrative,
not BTCUSDT contract parameters. See
`docs/futures-core/architecture.md` and
`docs/futures-core/audit-findings.md` for the formula, inference, source,
and limitations. The Stage 4 implementation and regression coverage are present; this remains a theoretical isolated liquidation-price estimate, not an actual liquidation execution.


## Isolated liquidation model — Stage 4

The isolated LONG/SHORT liquidation-price calculation is implemented as a
Decimal-only research estimate for Bybit BTCUSDT USDT linear perpetuals.
It is not integrated into the baseline backtester and is not an actual
liquidation execution price. The 1x LONG boundary is explicitly handled:
under the current zero-extra-margin assumptions, the formula has no positive
liquidation price. Stage 4's focused and full Python CI have passed (389 tests
in each workflow) for the declared model scope and supplied tier snapshot.


## Stage 5 — Mark Price intrabar liquidation detection

A separate offline detector checks a precomputed liquidation threshold
against Bybit BTCUSDT Mark Price candle OHLC: LONG uses low <= threshold,
SHORT uses high >= threshold, with equality included. Opening gaps are
reported separately. This module does not recalculate liquidation price,
estimate a fill, or integrate liquidation into the baseline backtester.
If a future candle simulation sees liquidation and a protective exit in the
same candle, liquidation is the conservative outcome. Focused and full
Python CI passed with 408 tests each on commit
`b9f67ac7a3a7cc355f9835dfd9c2f8136900bd8a`. The detector remains a separate
primitive and is not integrated into the baseline backtester.


## Stage 6 — симуляция частичных исполнений

Добавлен отдельный модуль `src/backtesting/partial_fills.py`; он пока не
подключён к существующему бэктестеру.

- Сигнал на закрытии свечи N исполняется не раньше `open` свечи N+1.
- Для каждой свечи обязательна пара Last Price OHLCV и Mark Price OHLC с
  одинаковым временем открытия. Last Price используется для цены исполнения
  и объёма; Mark Price сохраняется отдельно для последующей модели риска.
- В Bybit V5 для USDT linear поле `volume` выражено в базовой монете (BTC),
  а `turnover` — в USDT. Участие в объёме рассчитывается только по BTC
  `volume`; объёмы Mark Price не создаются.
- Политика `carry` моделирует дробление исполнения по следующим свечам
  до `max_candles`; `cancel` отменяет остаток после первой свечи.
- Лимиты участия для входа и стоп-выхода задаются отдельно.
- Проскальзывание на каждый fill = фиксированная составляющая спреда +
  настраиваемый линейный impact от `filled_qty / candle_volume`.
  Коэффициенты обязательны во входной конфигурации и пока не откалиброваны.
- Количество округляется вниз по `qtyStep`; цена округляется против позиции
  по `tickSize`; комиссия считается отдельно по каждому фактическому fill.
- В расчёт ликвидации в дальнейшем должны передаваться только фактически
  исполненное количество и средневзвешенная цена входа.

Для 5m эксперимента нужны оба набора истории 5m. Существующая проверенная
Mark Price выгрузка подтверждена для 15m и 1h; поддержка 5m в API-адаптере
сама по себе не означает, что 5m dataset уже загружен и проверен.
Официальная спецификация Bybit V5 Kline проверена 2026-12-05:
https://bybit-exchange.github.io/docs/v5/market/kline.

На этом этапе модуль остаётся самостоятельным: интеграции с baseline
бэктестером, расчёта позиции, ликвидации/стопов и финансового ledger нет.


**Проверка Stage 6:** commit
`3551a270bbadb907b9b0bbd830473ce33ebc5891` прошёл оба Python workflow
GitHub Actions 2026-12-05: **427 passed** в полном наборе и **427 passed**
в offline unit workflow. Pages build/deploy также успешен. Stage 6 закрыт
только как отдельный проверенный модуль; интеграция в бэктестер и ledger
не выполнены.


## Stage 7 — финансовый ledger

Добавлен `src/backtesting/ledger.py`: детерминированное воспроизведение
событий с Decimal-учётом баланса, realized/unrealized PnL, комиссий,
funding cashflow и изолированной маржи.

Ledger принимает:
- Mark Price updates;
- фактические fills, в том числе напрямую адаптированные из Stage 6;
- funding settlements с заданными ставкой и Mark Price;
- явно заданные депозиты, выводы и дополнительные cashflow (например,
  liquidation fee, только если сумма уже известна).

Основные инварианты:
- `balance = initial_balance + realized_pnl - fees_paid + funding_cashflow + external_cashflows`;
- `equity = balance + unrealized_pnl`.

IM/MM пересчитываются существующим Stage 3 модулем. Маржа резервируется и
не списывается повторно как комиссия. Положительная ставка funding означает,
что LONG платит, SHORT получает; отрицательная ставка меняет направление.

Stage 7 проверен на commit
`70d218b0b9a18b1a690ede5a77aaf0169bd9c840`: **451 passed** в полном Python
workflow и **451 passed** в offline unit workflow; Pages build/deploy успешен.

Ограничение: ledger остаётся самостоятельным модулем. Он не подключён к
baseline-бэктестеру и не рассчитывает исполнение ликвидации. Для ликвидации
нужны фактические входные события исполнения и отдельно подтверждённая сумма
комиссии; неизвестные значения не подставляются.


### Первый интеграционный контур Stage 8

Тестируемый API: `run_integrated_entry_simulation` из
`src.backtesting.integrated_simulation`. Он принимает явный `EntryIntent`,
синхронизированные Last Price/Mark Price свечи, параметры partial fills,
инструмента и Risk Limit tiers. Funding передаётся только явными
`FundingSettlementEvent`; автоматической загрузки funding в этом контуре нет.

Для подготовленного полного набора исторических входов используйте CLI
`src.market_data.bybit_history_bundle`. Он загружает отдельные Last Price,
Mark Price и Funding Rate серии; ограничения и формат описаны в разделе
«Stage 8 — paired historical data bundle» ниже. При обнаружении
ликвидационного триггера entry-контур останавливается и возвращает состояние
ledger до гипотетического исполнения ликвидации.


### Stage 8 — protective exits v1

Добавлен `src/backtesting/protective_exits.py`:
- Stop Loss и Take Profit имеют независимый источник триггера: `last_price` или `mark_price`.
- Срабатывание по OHLC приводит к исполнению в той же свече. Для гэпа используется Last Price open; иначе уровень триггера ограничивается диапазоном Last Price low/high.
- Исполнение всегда идёт по Last Price с неблагоприятным slippage, округлением по tickSize и лимитом `stop_exit_participation_rate`.
- Частичный остаток переносится на последующие свечи по Last Price open согласно `carry/cancel` и `max_candles`.
- Количество выхода ограничивается фактически открытой позицией; комиссии и fills передаются в Decimal ledger.
- `run_protective_exit_simulation` принимает уже открытую позицию и prior ledger events. Это отдельный контур выхода, пока не встроенный в единый вызов entry simulation.

### Stage 8 — арбитраж SL / TP / Liquidation

Добавлен `src/backtesting/intrabar_arbitration.py`, арбитраж подключён к
`run_protective_exit_simulation`:
- По умолчанию при неразрешимом конфликте SL/TP выбирается SL. Политика настраивается через `IntrabarArbitrationPolicy(protective_tie_break="stop_loss_first" | "take_profit_first")`.
- Если в одном неразрешимом OHLC-бакете одновременно затронута ликвидация и защитный выход, побеждает ликвидация. Она всегда определяется только по Mark Price.
- Событие, подтверждённое на открытии свечи, считается более ранним, чем событие, наблюдаемое только внутри этой свечи. Если на открытии одновременно пересечены несколько уровней, применяется консервативный tie-break.
- Без 1m используется OHLC родительской свечи и консервативный tie-break.
- Опционально можно передать `one_minute_bars_by_timestamp`: mapping от timestamp открытия родительской свечи к полному набору парных 1m Last/Mark свечей. Требуются непрерывность и точное совпадение агрегированных Last OHLCV и Mark OHLC с родительской свечой; если у родителя есть quote turnover, проверяется и его сумма. Неполные или расходящиеся данные отклоняются.
- В этом отдельном protective-exit runner при наличии 1m минутные свечи обрабатываются по порядку: триггерный slice исполняется в своей минутной свече, остаток переносится на следующий 1m open с отдельным лимитом объёма каждой минуты. Это поведение не используется единым lifecycle runner.
- `liquidation_triggered` останавливает симуляцию и возвращает текущий ledger до гипотетического исполнения ликвидации. Ликвидационный fill, bankruptcy price и liquidation fee не создаются.

Историческая заметка: этот раздел описывает отдельный protective-exit contour, который принимает уже открытую позицию. Единый Stage 8.6 runner теперь находится в `src/backtesting/lifecycle_simulation.py`. В нём 1m данные используются только для разрешения порядка событий; fills, volume participation и `max_candles` остаются на родительском интервале, чтобы не менять семантику частичных ордеров.


### Stage 8 — isolated liquidation execution and ledger settlement

Added `src/backtesting/liquidation_execution.py` and the separate
`LiquidationSettlementEvent` in the Decimal ledger.

- Ledger tracks allocated isolated position margin separately from wallet
  balance. Opening fills allocate entry notional / leverage; partial closes
  release that allocation pro rata.
- Funding payments consume balance available above the greater of current
  required IM and allocated position margin first. Any remaining payment
  reduces allocated isolated margin. If the payment exceeds both sources,
  replay fails closed.
- For a Risk Limit tier above the lowest, the model submits one IOC quantity
  equal to the difference between current Mark Price position value and the
  previous tier's risk limit, divided by Mark Price and rounded down to
  qtyStep. Lowest tier skips this reduction step.
- IOC volume is capped by an explicit, separate
  `ioc_participation_rate`; unfilled IOC quantity is cancelled, never carried.
  Last Price adverse OHLC boundary is used as a conservative execution
  reference, followed by explicit spread/impact slippage and taker fee.
- After the IOC, remaining position quantity, allocated margin, Mark Price
  tier and liquidation threshold are recalculated. If still triggered, a
  distinct liquidation-engine takeover event closes the remainder at the
  rounded Bankruptcy Price with no additional liquidation fee.
- The takeover settlement is not represented as a market fill. Actual
  matching-engine execution, insurance-fund surplus/deficit and ADL are not
  simulated.

Model boundaries: Bybit documents that insufficient available balance may
cause funding to be deducted from position Initial Margin. The exact free
balance waterfall and pro-rata margin release on partial close are explicit
simulation assumptions, not a claim to reproduce private exchange account
internals. Realized PnL from IOC fills is posted to wallet balance; it is not
automatically reallocated to remaining position margin. Intrabar event time
remains candle-bucket precision, and funding in the same timestamp as
liquidation settlement is rejected.

Configuration has no guessed liquidity default: callers must provide the IOC
participation rate, fixed spread and impact assumptions explicitly.



### Stage 8 — paired historical data bundle

Read-only downloader: `python -m src.market_data.bybit_history_bundle`.

Example of a requested UTC range (the command does not imply that this full range has been independently audited):

```bash
python -m src.market_data.bybit_history_bundle \
  --start 2026-09-06T14:00:00Z \
  --end 2026-12-05T14:00:00Z
```

The command downloads BTCUSDT linear:
- 15m and 1h Last Price OHLCV;
- 15m and 1h Mark Price OHLC;
- historical Funding Rate settlement events.

The bundle is saved under `data/bybit_history/` (ignored by Git). It contains
five CSV files and `BTCUSDT_history_bundle.manifest.json` with exact requested
range, Bybit V5 endpoint names, retrieval time, code revision, quality reports,
and SHA-256 hashes. Last Price and Mark Price are never merged.

Для запуска без локальной установки откройте GitHub → Actions →
**Bybit BTCUSDT historical data bundle** → Run workflow. По умолчанию уже
указан проверенный 90-дневный диапазон. После завершения скачивается один
artifact ZIP со всеми CSV и manifest; срок хранения artifact — 14 дней.

The validator requires complete, matching Last/Mark candle timestamps,
valid OHLC and volumes, and exact 1h aggregation from four 15m bars. Funding
events are checked for duplicates, missing expected settlement timestamps and
irregular intervals using the current instrument funding interval. Historical
changes to that interval are not available from the current instrument
snapshot, so this check is a declared diagnostic assumption, not proof of
historical schedule invariance. The command fails closed instead of filling
missing candles or synthesizing funding.

Offline CI validates parsers, pagination, quality checks, and manifest
persistence. The supplied seven-day bundle was separately inspected: its five
CSV hashes matched their manifests, the four candle series had complete and
aligned timestamps, and all 168 hourly Last Price and Mark Price bars exactly
matched aggregation of their 15-minute source bars. This closes the real-data
bundle check only for that supplied seven-day sample; it does not establish a
verified 90-day dataset or independently authenticate the archive's origin.


## Историческая заметка — Stage 8.5 main integration (2026-12-05)

Stage 8.5 was merged into `main` on 2026-12-05. Merge commit:
`fb742a8105dc93f56b33ad02b032a48792af4313`. The PR-head Python CI workflows
both passed with 515 tests. The tests were run in GitHub Actions; no local
pytest run is claimed. На момент этой записи Stage 8.6 был следующим
планируемым gate; позднее он был реализован и закрыт (см. актуальный статус
в начале README).


## Исторический снимок инженерного статуса — 2026-12-05 (Stage 8.6)

**Stage 8.6 — unified simulation lifecycle: CLOSED.** Integrated into
`main` through PR #3 (merge commit
`10ddbcff685a972d64f4e323af9b94807d37678d`). The unified runner is
`src/backtesting/lifecycle_simulation.py`:
`run_unified_lifecycle_simulation(...)`. It composes entry partial fills,
Mark Price risk/liquidation, SL/TP arbitration and exits, isolated liquidation
execution, funding and Decimal ledger replay in one offline lifecycle.
Synthetic and supplied real-history regressions are included.

Post-merge GitHub Actions on that exact `main` commit passed:
- `build` — success.
- `test` — success.
- `unit-tests` — success.
- GitHub Pages `deploy` and build-status reporting — success.

Scope remains Bybit V5 BTCUSDT USDT linear, Isolated / One-Way. The runner
does not provide tick-level chronology, private account reconciliation, or
real order execution. The legacy float-based `engine.py` remains unchanged.
No profitability claim is made.

**Историческая заметка, заменена актуальным статусом выше:** на момент этой записи Stage 9.4 ещё ожидал фиксации параметров. Пользователь утвердил границы Train/Validation/Test, шесть folds и bootstrap block в Protocol 0.2.0; H1 lifecycle integration теперь реализована, но не оценена на полном frozen dataset.
