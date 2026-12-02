# Zexora Launcher 2.1.1

### 2.1.1 — Font Fix
- Select an installed UI and console font with verified Latin, Russian and Ukrainian glyphs; register Windows system fonts explicitly in Qt offscreen mode.
- Use a single verified family in the Qt stylesheet. AutoTest fails if styled widget fonts cannot render the required alphabet and includes font-check logs with screenshots.
- No fonts are redistributed. Emoji coverage and actual screenshot appearance are checked separately.


### 2.1.0 — Modpack Update
- Select exact public modpack versions from Modrinth, CurseForge, FTB, ATLauncher and Technic Solder. CurseForge requires an authorized API key. External installation remains experimental and unsupported formats are rejected.
- Select a newer version before updating; preview current version and count of changed/deleted original files. Exact file-level merge validation is still performed at installation; this is not a complete file diff.
- Import a selected Prism/MultiMC instance directory without an archive, retaining game data and ignoring launcher account files/custom components. Close the source game first.
- Ignore known server-only Forge dependencies and conditional Quilt dependencies in basic repair suggestions.
- AI service unchanged; AutoTest remains enabled.


### 2.0.3 — Stability Update
- Cached downloads must match both expected size and SHA-1; bounded downloads of unknown size and more responsive cancellation.
- Cancel mod update batches and dependency repair; successful individual mod transactions are retained, outstanding updates remain available.
- Earlier crash diagnostics and credential redaction in task history.
- AutoTest: Windows Qt screenshots in three language/theme combinations, live Minecraft display captures and mobile-readable Actions summaries. These are smoke tests, not evidence of gameplay or real Microsoft sign-in.
- Shared AI service is unchanged.


### 2.0.2
- Reversible, user-confirmed conflict resolution options.
- Managed in-place modpack upgrades with a separate backup, preserving local files and refusing overlapping edits. Existing packs without an original manifest require a separate install.
- Experimental FTB, ATLauncher and Technic Solder installation for supported public manifests with checksums; unsupported/custom formats require manual import.
- AI service configuration is unchanged. Real-world compatibility is still subject to testing.


**Стабильная версия** · Windows / macOS / Linux

[Скачать Zexora](https://github.com/Felykxzy/felykxzy.github.io/releases/tag/launcher) · [Веб-сборщик модов](https://felykxzy.github.io/minecraft/)

Zexora — самостоятельный лаунчер Minecraft Java с Fabric, Quilt, Forge и NeoForge. Поддерживает автоматическую установку Java, каталог модов и модпаков, генерацию сборок по описанию, восстановление миров и откат обновлений модов.

## Переход с Preview (RC1/RC2)

Закрой Preview и Minecraft, затем в стабильном лаунчере открой Настройки → О программе → Импортировать сборки Preview. Сборки, миры, резервные копии и настройки экземпляров копируются отдельно: существующие сборки не перезаписываются, повторный импорт уже перенесённых экземпляров пропускается. Исходные файлы остаются на месте. Общие настройки, API-ключи и аккаунты не переносятся автоматически; в Microsoft нужно войти заново.

## Веб-сборщик и прежний инструмент для Prism Launcher

Есть две версии. **Веб-страница** (`/minecraft/`, без установки, работает и на телефоне, собирает `.mrpack`, только Modrinth) и **программа для компьютера** (ниже, умеет ещё CurseForge и ставить моды прямо в папку).

Пишешь, какую сборку хочешь, программа находит моды, скачивает их и собирает один файл для Prism.

## Как пользоваться
1. Скачай папку `minecraft` и запусти `Запуск.bat`. Если Python на компьютере нет, файл сам скачает и поставит его (права администратора не нужны). Если рядом нет самой программы, он скачает и её.
2. Если запускаешь вручную: `python zeksi_launcher.py` (нужен Python 3.8+).
3. Напиши желания через запятую: `магия, оптимизация, шейдеры, create, миникарта`.
   Жанры (магия, техно, приключения, еда, мобы, декор...) программа подбирает сама, а всё остальное ищет как название мода.
4. Хочешь выбрать моды сам: нажми «Выбрать моды вручную…». Откроется каталог с иконками, описанием и числом скачиваний, как в библиотеке. Ищи по названию или жанру, нажимай на карточки нужных модов и жми «Добавить». Они попадут в сборку вместе с теми, что подобрала программа.
5. Выбери версию Minecraft и загрузчик (Fabric, Forge, NeoForge), нажми «Собрать».
6. Два способа получить моды:
   - **Сразу в лаунчер:** нажми «Выбрать» у папки экземпляра (в Prism: правый клик на сборке → «Папка»), потом «Положить моды в папку экземпляра». Версия и загрузчик подставятся сами, если это экземпляр Prism. Подойдёт любой лаунчер, где есть папка `mods`: программа просто кладёт туда файлы и ничего чужого не удаляет.
   - **Новая сборка в Prism:** «Собрать файл для импорта», потом Добавить экземпляр → Импорт → выбери `.zip`.
   Версия игры и загрузчик экземпляра должны совпадать с теми, что выбраны в программе.

## CurseForge
Сначала ищем на Modrinth (ключ не нужен). Если мода там нет, берём с CurseForge. Для этого нужен бесплатный ключ: console.curseforge.com → вход → API keys. Ключ сохраняется только на твоём компьютере (`~/.zeksi_modpack.json`).
Если автор запретил скачивание программами, мод попадёт в отчёт со ссылкой для ручной загрузки.

## Проверка
`python test_modpack.py` проверяет логику на подставных данных, без интернета.

## Что умеет приложение

- Само находит Prism Launcher и создаёт в нём новую сборку (нужная версия игры, загрузчик, моды). Ничего импортировать не надо.
- Каждый мод проверяется: размер, контрольная сумма, целый ли jar. Недокачанные и битые файлы скачиваются заново. В конце все файлы проверяются ещё раз с диска.
- Если хоть один мод не скачался, приложение честно скажет об этом (окно и журнал), а не «всё готово».
- Размер сборки до ~250 модов и описание словами через ИИ (OpenRouter, твой ключ).
- Каталог модов: вся библиотека Modrinth для твоей версии и загрузчика, по 50 штук с кнопкой «Показать ещё», сортировка, можно показать и библиотеки.

## Запуск игры прямо из программы
После сборки нажми **«▶ ОТКРЫТЬ ИГРУ»**.
- «Собрать и добавить в Prism»: игра откроется через Prism сама.
- «Собрать для обычного лаунчера»: программа ставит Fabric (или Quilt), делает профиль и открывает обычный лаунчер Minecraft, профиль уже выбран. Для Forge и NeoForge используй Prism.
Первый запуск может долго качать игру, это нормально.

## Zexora: свой лаунчер (ранее Torchlight)
Настоящее приложение для Windows (Qt, как Prism): своё окно, светлая и тёмная тема, обложки сборок, поиск по Ctrl+K, языки русский, украинский и английский. Установи через `Torchlight-Setup.exe` (кнопка на странице сборщика) или запусти `Запуск.bat`.

Что умеет: Fabric, Quilt, Forge и NeoForge; шейдеры и ресурспаки из Modrinth; список серверов с онлайном и кнопкой «Играть здесь»; импорт сборок (.mrpack, CurseForge, Prism) и экспорт в .mrpack; скины (смена только в аккаунте Microsoft); подбор памяти под число модов; кнопка «Остановить»; время игры и подсказка, почему вылетела игра; автообновление на Windows. Есть версии для Mac и Linux (на Mac открывай правой кнопкой, «Открыть»).

Настройки как в Prism (Ctrl+запятая): язык и тема, своя Java или та, что лаунчер скачает сам, память и параметры JVM (общие и для каждой сборки), размер окна игры, полноэкранный режим, число одновременных загрузок, аккаунты, ключи CurseForge, OpenRouter и Microsoft Client ID. Сообщения о ходе загрузки пока только по-русски.
- **Библиотека**: все сборки плитками, «Продолжить» с последней, играть одним нажатием.
- **Новая сборка**: версия, загрузчик (Fabric, Quilt, Forge, NeoForge или без модов), описание словами, размер от 30 до 250 модов, подбор с ИИ.
- **Каталог**: поиск в Modrinth и CurseForge сразу, фильтры по жанрам, «Установлен» у уже добавленных.
- **Внутри сборки**: список модов, обновление всех модов одной кнопкой (лаунчер сам проверяет новые версии при открытии сборки), копии миров, память для игры, журнал игры, кнопки «Копия» (дубликат сборки) и «Ярлык» (значок на рабочем столе, который сразу запускает сборку).
- **Компоненты**: отдельная вкладка смены Minecraft и загрузчика; список версий Fabric, Quilt, Forge, NeoForge из официальных метаданных.
- **Менеджер модов**: блокировки версий, фильтры включённых/выключенных/заблокированных модов и обновлений, каналы Release/Beta/Alpha; обновления Modrinth и CurseForge (при наличии API-ключа).
- **Моды**: галочка у каждого мода выключает его, не удаляя. Лаунчер читает, кому какой мод нужен: предупреждает при удалении и ставит недостающие одной кнопкой.
- **Смена версии**: в настройках сборки можно сменить версию игры и загрузчик. Старые моды сохраняются, неподходящие находятся и выключаются кнопкой.
- **Готовые сборки**: поиск и установка сборок из Modrinth и CurseForge (для CurseForge нужен ключ).
- **Статистика**: сколько всего сыграно, за неделю, самый долгий заход, столбики по дням и время по сборкам.
- **Игроки**: офлайн-ник или вход через Microsoft.
- Всё лежит в `%APPDATA%\Torchlight` (сборки, игра, Java). Старый сборщик для Prism остаётся: `python zeksi_modpack.py`.
- Forge и NeoForge поддерживаются самостоятельным лаунчером. Совместимость отдельных модов зависит от выбранной версии игры и загрузчика.

### Вход через Microsoft (Client ID)
Для входа в лицензионный аккаунт Microsoft нужен Client ID приложения: portal.azure.com → Microsoft Entra ID → Регистрация приложений → Новая регистрация → «Личные учётные записи Microsoft» → в «Проверка подлинности» включи «Разрешить общедоступные клиентские потоки». Скопируй «Идентификатор приложения (клиента)» в Настройки лаунчера. Важно: Mojang сама решает, каким приложениям разрешён доступ к игре (форма на aka.ms/AppRegInfo), пока её нет, вход может не сработать. Тогда играй офлайн или через обычный лаунчер.
