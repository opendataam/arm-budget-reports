import textwrap
from pathlib import Path

import nbformat

ROOT = Path(__file__).resolve().parents[1]

TEXT = {
    "en": {
        "title": "# Armenia state budget reports: SQL, trends and anomalies\n\nThis notebook uses `data/arm_budget_reports.duckdb` in **read-only** mode. It covers the source inventory, official titles, core trilingual labels, numeric observations, monetary trends, statistical anomalies, transfers to communities and marzes, narrative text, quality checks and lineage to original cells. Saved outputs make the notebook readable without execution; **Run → Run All Cells** reproduces them after `make install` and a database build.",
        "model": "## 1. Connection and model\n\n`v_source_file` combines direct files and archive members. `v_budget_observation` has one row per recognized numeric source cell. `budget_year` comes from the publication page; `reference_year` comes from the column header or, marked by `period_source`, from the table title. `value_basis` tells whether a column is actual, approved, draft and so on, `row_code_path` carries classification codes, and `is_duplicate` marks repeated tables. `value` is unscaled, while `value_amd` is a separate conversion for known AMD units. The examples preserve source rows and make every aggregation rule explicit.",
        "inventory": "## 2. Source inventory\n\nThe tables summarize physical files and the main database objects. The first chart counts direct downloads by budget year; the second compares all extracted file formats. Value labels and horizontal bars make the distributions easier to scan.",
        "titles": "## 3. Official titles and translations\n\nParallel Ministry pages supply some English and Russian titles. The `translation` table records the method, review flag and core scope. The required dictionary covers document/table titles and labels used in at least 100 numeric observations; other labels can fall back to source text.",
        "numbers": "## 4. Numeric coverage and units\n\n`value_kind` separates monetary amounts, percentages, years, codes and other numbers. `unknown` is intentional when the source does not provide enough context. The first chart shows publication coverage by year; the second uses a logarithmic scale because generic numeric cells greatly outnumber other categories.",
        "series": "## 5. Monetary trend\n\nThe query selects the recurring lexical total with the widest budget-year coverage. For each year it explicitly takes the **maximum published value** among matching final-source rows and reports how many rows and files were matched. This is a reproducible exploration rule, not a consolidated official series. Gaps remain visible, and source labels are retained for verification.",
        "anomalies": "## 6. Year-over-year changes and statistical anomalies\n\nYear-over-year change is calculated only between **consecutive available years**. Values outside 1.5× the interquartile range are marked as statistical anomalies and highlighted on the same monetary trend. These are candidates for source verification, not automatic data errors.",
        "negative": "## 7. Negative amounts as review candidates\n\nNegative monetary cells can represent adjustments, financing or corrections. This example counts them by publication year in final documents and lists the largest absolute values from the latest available year. Each row retains its source file and URL.",
        "percent": "## 8. Percentage observations\n\nPercentages remain on their published 0–100-style scale rather than being converted to fractions. The table shows the largest absolute values from the latest final year; the histogram focuses on the conventional 0–100 range.",
        "communities": "## 9. Transfers to communities and marzes\n\nEqualization dotations, environmental-fee subventions and participatory budgeting subventions are allocated community by community in budget annexes. `dim_marz` and `dim_community` name marzes and communities in three languages (community names are transliterated); `v_community_transfer_annual` takes one annual amount per community from one source file per year, and `v_marz_transfer_annual` sums it by marz. The first table follows the dotations of each marz; the second lists the largest dotations of the latest adopted year. Communities enlarged in 2016–2022 keep the id of the settlement of the same name, so compare years across the amalgamations with care.",
        "text": "## 10. Narrative search\n\n`v_text_block` searches laws, decisions, messages and explanatory text. Long narrative remains in the source language; short selected blocks can have translations. Change `search_term` to explore the collection.",
        "lineage": "## 11. From a number to its source\n\nThe analytical observation retains `(file_id, table_index, row_num, col_num)`. Joining `raw_cell`, `meta_table` and `v_source_file` returns the original value, worksheet/table, URL and local file path.",
        "quality": "## 12. Quality checks\n\n`qc_summary` distinguishes source limitations (`WARN`) from structural errors (`ERROR`). Check failed parsing, scanned PDFs without text and incomplete core translation coverage before interpreting results.",
        "custom": "## 13. Adapt the queries\n\nSearch translated row labels with a SQL parameter. Add exact file, table, unit, period and family filters for your own analysis. To execute and save all language versions, run `make notebook`; for interactive use, run `make lab LANG=en`.",
        "files_title": "Direct source files by budget year", "files_x": "Budget year", "files_y": "Direct files",
        "formats_title": "Physical files by format", "formats_x": "Files", "formats_y": "Format",
        "observations_title": "Numeric observations by budget year", "observations_x": "Budget year", "observations_y": "Million source cells",
        "kinds_title": "Numeric observations by kind (log scale)", "kinds_x": "Observations", "kinds_y": "Kind",
        "series_title": "Maximum matching published TOTAL", "series_x": "Budget year", "series_y": "Billion AMD",
        "anomaly_title": "Monetary trend with statistical anomalies", "anomaly_label": "Statistical anomaly",
        "negative_title": "Negative monetary cells in final documents", "negative_recent_title": "Negative monetary cells, 2018 onward", "negative_x": "Budget year", "negative_y": "Source cells",
        "percent_title": "Latest final-year percentages in the 0–100 range", "percent_x": "Published percent", "percent_y": "Source cells",
        "search_term": "budget", "label_search": "total", "closed": "Connection closed.",
    },
    "ru": {
        "title": "# Государственные бюджеты Армении: SQL, тренды и аномалии\n\nТетрадь использует `data/arm_budget_reports.duckdb` в режиме **только чтение**. Показаны инвентарь источников, официальные названия, основной трёхъязычный словарь, числовые наблюдения, денежные тренды, статистические аномалии, трансферты общинам и марзам, тексты, проверки качества и связь с исходными ячейками. Сохранённые результаты доступны без запуска; **Run → Run All Cells** воспроизводит их после `make install` и сборки базы.",
        "model": "## 1. Подключение и модель\n\n`v_source_file` объединяет прямые файлы и членов архивов. `v_budget_observation` содержит строку на распознанную числовую ячейку. `budget_year` получен от страницы публикации, `reference_year` — из шапки столбца или, с отметкой в `period_source`, из заголовка таблицы. `value_basis` показывает, факт это, утверждённый бюджет, проект и т. д., `row_code_path` содержит коды классификаций, `is_duplicate` отмечает повторные таблицы. `value` не масштабируется; `value_amd` — отдельный пересчёт для известных единиц AMD. Все правила агрегирования в примерах заданы явно, а исходные строки сохраняются.",
        "inventory": "## 2. Инвентарь источников\n\nТаблицы показывают физические файлы и основные объекты базы. Первый график считает прямые загрузки по годам бюджета, второй сравнивает форматы всех извлечённых файлов. Подписи значений и горизонтальные столбцы упрощают сравнение.",
        "titles": "## 3. Официальные названия и переводы\n\nПараллельные страницы Минфина дают часть русских и английских названий. Таблица `translation` хранит способ, признак проверки и принадлежность к основному словарю. Обязательный словарь включает названия документов/таблиц и подписи, встречающиеся не менее чем в 100 числовых наблюдениях; остальные могут использовать исходный текст.",
        "numbers": "## 4. Числовое покрытие и единицы\n\n`value_kind` разделяет суммы, проценты, годы, коды и прочие числа. `unknown` используется намеренно, если контекста источника недостаточно. Первый график показывает покрытие публикаций по годам; во втором применена логарифмическая шкала, поскольку общих числовых ячеек значительно больше остальных категорий.",
        "series": "## 5. Денежный тренд\n\nЗапрос выбирает повторяющуюся лексическую итоговую строку с наибольшим покрытием бюджетных лет. Для каждого года явно берётся **максимальное опубликованное значение** среди совпадающих строк окончательных документов и показывается число таких строк и файлов. Это воспроизводимое правило исследования, а не официальный сводный ряд. Пропуски лет сохраняются, а исходные подписи доступны для проверки.",
        "anomalies": "## 6. Годовая динамика и статистические аномалии\n\nГодовое изменение рассчитывается только между **соседними доступными годами**. Значения за пределами 1,5 межквартильного размаха отмечаются как статистические аномалии и выделяются на денежном графике. Это кандидаты для проверки источника, а не автоматически установленные ошибки данных.",
        "negative": "## 7. Отрицательные суммы как кандидаты для проверки\n\nОтрицательные денежные ячейки могут обозначать корректировки, финансирование или исправления. Пример считает их по годам в окончательных документах и показывает наибольшие по модулю значения последнего доступного года. Для каждой строки сохраняются файл и URL источника.",
        "percent": "## 8. Процентные наблюдения\n\nПроценты сохраняются в опубликованной шкале и не превращаются в доли. В таблице показаны наибольшие по модулю значения последнего окончательного года, а гистограмма относится к привычному диапазону 0–100.",
        "communities": "## 9. Трансферты общинам и марзам\n\nВыравнивающие дотации, субвенции за счёт экологических платежей и субвенции на партисипативное бюджетирование распределяются по общинам в приложениях к бюджету. `dim_marz` и `dim_community` называют марзы и общины на трёх языках (названия общин транслитерированы); `v_community_transfer_annual` берёт одну годовую сумму на общину из одного файла-источника за год, а `v_marz_transfer_annual` суммирует её по марзам. Первая таблица показывает дотации каждого марза, вторая — крупнейшие дотации последнего принятого года. Общины, укрупнённые в 2016–2022 годах, получают идентификатор одноимённого поселения, поэтому годы до и после укрупнения сравнивайте осторожно.",
        "text": "## 10. Поиск по текстам\n\n`v_text_block` ищет в законах, решениях, посланиях и пояснениях. Длинные тексты остаются на языке оригинала; выбранные короткие блоки могут иметь переводы. Измените `search_term` для своего поиска.",
        "lineage": "## 11. От числа к источнику\n\nНаблюдение хранит `(file_id, table_index, row_num, col_num)`. Соединение `raw_cell`, `meta_table` и `v_source_file` возвращает исходное значение, лист/таблицу, URL и локальный путь.",
        "quality": "## 12. Проверки качества\n\n`qc_summary` различает ограничения источников (`WARN`) и структурные ошибки (`ERROR`). Перед анализом проверяйте сбои разбора, сканированные PDF без текста и неполный основной словарь.",
        "custom": "## 13. Как изменить запросы\n\nПоиск по переведённым подписям строк использует SQL-параметр. Добавьте точные фильтры файла, таблицы, единицы, периода и типа для собственного анализа. Для выполнения всех версий запустите `make notebook`; для интерактивной работы — `make lab LANG=ru`.",
        "files_title": "Прямые файлы источников по годам бюджета", "files_x": "Год бюджета", "files_y": "Прямые файлы",
        "formats_title": "Физические файлы по форматам", "formats_x": "Файлы", "formats_y": "Формат",
        "observations_title": "Числовые наблюдения по годам бюджета", "observations_x": "Год бюджета", "observations_y": "Млн ячеек источника",
        "kinds_title": "Числовые наблюдения по типам (логарифмическая шкала)", "kinds_x": "Наблюдения", "kinds_y": "Тип",
        "series_title": "Максимальный совпадающий опубликованный ИТОГ", "series_x": "Год бюджета", "series_y": "Млрд драмов",
        "anomaly_title": "Денежный тренд и статистические аномалии", "anomaly_label": "Статистическая аномалия",
        "negative_title": "Отрицательные денежные ячейки в окончательных документах", "negative_recent_title": "Отрицательные денежные ячейки, с 2018 года", "negative_x": "Год бюджета", "negative_y": "Ячейки источника",
        "percent_title": "Проценты последнего окончательного года в диапазоне 0–100", "percent_x": "Опубликованный процент", "percent_y": "Ячейки источника",
        "search_term": "бюджет", "label_search": "итого", "closed": "Подключение закрыто.",
    },
    "hy": {
        "title": "# Հայաստանի պետական բյուջեներ․ SQL, միտումներ և անոմալիաներ\n\nԱյս նոթբուքը օգտագործում է `data/arm_budget_reports.duckdb`-ը **միայն ընթերցման** ռեժիմով։ Ցուցադրվում են աղբյուրների ցանկը, պաշտոնական անվանումները, եռալեզու հիմնական բառարանը, թվային դիտարկումները, դրամական միտումները, վիճակագրական անոմալիաները, համայնքներին և մարզերին տրանսֆերտները, տեքստերը, որակի ստուգումներն ու բնօրինակ բջիջների կապերը։ Պահված արդյունքները կարելի է կարդալ առանց գործարկման. **Run → Run All Cells**-ը վերարտադրում է դրանք `make install`-ից և բազայի կառուցումից հետո։",
        "model": "## 1. Միացում և մոդել\n\n`v_source_file`-ը միավորում է ուղղակի ֆայլերն ու արխիվների անդամները։ `v_budget_observation`-ը ունի մեկ տող յուրաքանչյուր ճանաչված թվային բջիջի համար։ `budget_year`-ը գալիս է հրապարակման էջից, `reference_year`-ը՝ սյան վերնագրից կամ, `period_source`-ում նշմամբ, աղյուսակի վերնագրից։ `value_basis`-ը ցույց է տալիս՝ փաստացի է, հաստատված, նախագիծ և այլն, `row_code_path`-ը պարունակում է դասակարգման կոդերը, իսկ `is_duplicate`-ը նշում է կրկնվող աղյուսակները։ `value`-ը չի մասշտաբավորվում, իսկ `value_amd`-ը առանձին վերածում է հայտնի AMD միավորների համար։ Համախմբման բոլոր կանոնները բացահայտ են, իսկ բնօրինակ տողերը պահպանվում են։",
        "inventory": "## 2. Աղբյուրների ցանկ\n\nԱղյուսակները ամփոփում են ֆիզիկական ֆայլերն ու բազայի հիմնական օբյեկտները։ Առաջին գծապատկերը հաշվում է ուղղակի ներբեռնումները ըստ բյուջետային տարվա, երկրորդը համեմատում է բացված ֆայլերի ձևաչափերը։ Արժեքների պիտակներն ու հորիզոնական սյուները հեշտացնում են համեմատությունը։",
        "titles": "## 3. Պաշտոնական անվանումներ և թարգմանություններ\n\nՆախարարության զուգահեռ էջերը տալիս են որոշ անգլերեն և ռուսերեն անվանումներ։ `translation` աղյուսակը պահում է եղանակը, վերանայման նշանը և հիմնական բառարանի շրջանակը։ Պարտադիր բառարանը ներառում է փաստաթղթերի/աղյուսակների անվանումներն ու առնվազն 100 թվային դիտարկումներում օգտագործված պիտակները. մնացածը կարող են օգտագործել բնօրինակ տեքստը։",
        "numbers": "## 4. Թվային ծածկույթ և միավորներ\n\n`value_kind`-ը տարբերակում է գումարները, տոկոսները, տարիները, կոդերն ու այլ թվերը։ `unknown`-ը միտումնավոր է, երբ աղբյուրի համատեքստը բավարար չէ։ Առաջին գծապատկերը ցույց է տալիս հրապարակումների ծածկույթը ըստ տարիների. երկրորդում լոգարիթմական սանդղակ է, քանի որ ընդհանուր թվային բջիջները շատ ավելին են քան մնացած տեսակները։",
        "series": "## 5. Դրամական միտում\n\nՀարցումը ընտրում է բյուջետային տարիների լայն ծածկույթ ունեցող կրկնվող բառաձևային հանրագումարը։ Յուրաքանչյուր տարվա համար բացահայտ վերցվում է վերջնական փաստաթղթերի համընկնող տողերի **առավելագույն հրապարակված արժեքը** և ցուցադրվում համընկնող տողերի ու ֆայլերի քանակը։ Սա վերարտադրելի ուսումնասիրման կանոն է, ոչ թե պաշտոնական ամփոփ շարք։ Բաց տարիները պահպանվում են, իսկ բնօրինակ պիտակները հասանելի են ստուգման համար։",
        "anomalies": "## 6. Տարեկան փոփոխություններ և վիճակագրական անոմալիաներ\n\nՏարեկան փոփոխությունը հաշվարկվում է միայն **հաջորդական առկա տարիների** միջև։ Միջքվարտիլային տիրույթի 1,5-ապատիկից դուրս արժեքները նշվում են որպես վիճակագրական անոմալիաներ և ընդգծվում դրամական գծապատկերում։ Դրանք աղբյուրի ստուգման թեկնածուներ են, ոչ թե ինքնաշխատ հաստատված սխալներ։",
        "negative": "## 7. Բացասական գումարներ որպես ստուգման թեկնածուներ\n\nԲացասական դրամական բջիջները կարող են ներկայացնել ճշգրտումներ, ֆինանսավորում կամ ուղղումներ։ Օրինակը հաշվում է դրանք ըստ վերջնական փաստաթղթերի տարիների և ցուցադրում վերջին առկա տարվա ամենամեծ բացարձակ արժեքները։ Յուրաքանչյուր տող պահպանում է աղբյուրի ֆայլն ու URL-ը։",
        "percent": "## 8. Տոկոսային դիտարկումներ\n\nՏոկոսները մնում են հրապարակված սանդղակում և չեն վերածվում կոտորակների։ Աղյուսակում են վերջին վերջնական տարվա ամենամեծ բացարձակ արժեքները, իսկ հիստոգրամը վերաբերում է 0–100 սովորական միջակայքին։",
        "communities": "## 9. Տրանսֆերտներ համայնքներին և մարզերին\n\nՀամահարթեցման դոտացիաները, բնապահպանական վճարներից սուբվենցիաները և մասնակցային բյուջետավորման սուբվենցիաները բյուջեի հավելվածներում բաշխվում են համայնք առ համայնք։ `dim_marz`-ը և `dim_community`-ն անվանում են մարզերն ու համայնքները երեք լեզվով (համայնքների անվանումները տառադարձված են). `v_community_transfer_annual`-ը վերցնում է մեկ տարեկան գումար յուրաքանչյուր համայնքի համար՝ տարվա մեկ աղբյուր-ֆայլից, իսկ `v_marz_transfer_annual`-ը գումարում է այն ըստ մարզերի։ Առաջին աղյուսակը ցույց է տալիս յուրաքանչյուր մարզի դոտացիաները, երկրորդը՝ վերջին ընդունված տարվա ամենամեծ դոտացիաները։ 2016–2022 թվականներին խոշորացված համայնքները ստանում են համանուն բնակավայրի նույնացուցիչը, ուստի խոշորացումից առաջ և հետո տարիները համեմատեք զգուշությամբ։",
        "text": "## 10. Որոնում պատմողական տեքստում\n\n`v_text_block`-ը փնտրում է օրենքներում, որոշումներում, ուղերձներում և բացատրություններում։ Երկար տեքստը մնում է բնօրինակ լեզվով, իսկ ընտրված կարճ բլոկները կարող են թարգմանություն ունենալ։ Փոխեք `search_term`-ը։",
        "lineage": "## 11. Թվից դեպի աղբյուրը\n\nԴիտարկումը պահում է `(file_id, table_index, row_num, col_num)`-ը։ `raw_cell`, `meta_table` և `v_source_file` միացումը վերադարձնում է բնօրինակ արժեքը, թերթը/աղյուսակը, URL-ն ու տեղային ուղին։",
        "quality": "## 12. Որակի ստուգումներ\n\n`qc_summary`-ը տարբերակում է աղբյուրի սահմանափակումները (`WARN`) և կառուցվածքային սխալները (`ERROR`)։ Մեկնաբանությունից առաջ ստուգեք մշակման սխալները, տեքստ չունեցող սկանավորված PDF-երը և հիմնական բառարանի թերի ծածկույթը։",
        "custom": "## 13. Հարցումների փոփոխություն\n\nԹարգմանված տողերի պիտակների որոնումը կատարվում է SQL պարամետրով։ Ձեր վերլուծության համար ավելացրեք ճշգրիտ ֆայլի, աղյուսակի, միավորի, ժամանակաշրջանի և տեսակի զտիչներ։ Բոլոր տարբերակները կատարելու համար գործարկեք `make notebook`, ինտերակտիվ աշխատանքի համար՝ `make lab LANG=hy`։",
        "files_title": "Ուղղակի աղբյուրի ֆայլեր ըստ բյուջետային տարվա", "files_x": "Բյուջեի տարի", "files_y": "Ուղղակի ֆայլեր",
        "formats_title": "Ֆիզիկական ֆայլեր ըստ ձևաչափի", "formats_x": "Ֆայլեր", "formats_y": "Ձևաչափ",
        "observations_title": "Թվային դիտարկումներ ըստ բյուջետային տարվա", "observations_x": "Բյուջեի տարի", "observations_y": "Միլիոն աղբյուրի բջիջներ",
        "kinds_title": "Թվային դիտարկումներ ըստ տեսակի (լոգարիթմական սանդղակ)", "kinds_x": "Դիտարկումներ", "kinds_y": "Տեսակ",
        "series_title": "Համընկնող հրապարակված ՀԱՆՐԱԳՈՒՄԱՐԻ առավելագույն արժեքը", "series_x": "Բյուջեի տարի", "series_y": "Միլիարդ դրամ",
        "anomaly_title": "Դրամական միտում և վիճակագրական անոմալիաներ", "anomaly_label": "Վիճակագրական անոմալիա",
        "negative_title": "Բացասական դրամական բջիջներ վերջնական փաստաթղթերում", "negative_recent_title": "Բացասական դրամական բջիջներ, 2018 թվականից", "negative_x": "Բյուջեի տարի", "negative_y": "Աղբյուրի բջիջներ",
        "percent_title": "Վերջին վերջնական տարվա տոկոսներ 0–100 միջակայքում", "percent_x": "Հրապարակված տոկոս", "percent_y": "Աղբյուրի բջիջներ",
        "search_term": "բյուջե", "label_search": "ընդամենը", "closed": "Միացումը փակված է։",
    },
}


def code(value: str) -> str:
    return textwrap.dedent(value).strip()


def build_notebook(lang: str):
    text = TEXT[lang]
    notebook = nbformat.v4.new_notebook()
    notebook.metadata.update({"kernelspec": {"name": "python3", "display_name": "Python 3 (ipykernel)", "language": "python"}, "language_info": {"name": "python"}})
    cells = notebook.cells
    cells.append(nbformat.v4.new_markdown_cell(text["title"]))
    cells.append(nbformat.v4.new_markdown_cell(text["model"]))
    cells.append(nbformat.v4.new_code_cell(code(f"""
        from pathlib import Path
        import duckdb
        import matplotlib.pyplot as plt
        import pandas as pd

        ROOT = next((path for path in (Path.cwd(), *Path.cwd().parents) if (path / 'pyproject.toml').exists()), None)
        if ROOT is None:
            raise RuntimeError('Repository root was not found')
        DB_PATH = ROOT / 'data' / 'arm_budget_reports.duckdb'
        if not DB_PATH.exists():
            raise FileNotFoundError('Run `make build` from the repository root first')
        con = duckdb.connect(str(DB_PATH), read_only=True)
        def query(sql, params=None):
            return con.execute(sql, params or []).df()
        def polish(ax, grid_axis='y'):
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.set_axisbelow(True)
            ax.grid(axis=grid_axis, alpha=0.22)
        ROW = 'row_label_{lang}'
        COLUMN = 'column_label_{lang}'
        TITLE = 'title_{lang}'
        PLOT = {{key: value for key, value in {text!r}.items() if key.endswith(('_title', '_x', '_y')) or key in ('search_term', 'label_search', 'anomaly_label', 'closed')}}
        COLORS = {{'blue': '#2563EB', 'teal': '#0F766E', 'orange': '#EA580C', 'red': '#DC2626', 'purple': '#7C3AED'}}
        plt.rcParams.update({{'figure.figsize': (12, 5.5), 'figure.dpi': 120, 'axes.grid': False,
                             'axes.titleweight': 'bold', 'axes.titlesize': 13, 'font.family': 'DejaVu Sans',
                             'axes.unicode_minus': False}})
        pd.set_option('display.max_colwidth', 140)
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["inventory"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        inventory = query('''
            SELECT CASE archive_depth WHEN 0 THEN 'direct' ELSE 'archive member' END AS source_layer,
                   ext, source_lang, count(*) AS files, sum(n_tables) AS tables, sum(numeric_cells) AS observations
            FROM v_source_file GROUP BY ALL ORDER BY source_layer, ext, source_lang
        ''')
        objects = query('''
            SELECT 'raw_cell' AS object, count(*) AS rows FROM raw_cell
            UNION ALL SELECT 'text_block', count(*) FROM text_block
            UNION ALL SELECT 'budget_observation', count(*) FROM budget_observation
            UNION ALL SELECT 'translation', count(*) FROM translation
            UNION ALL SELECT 'meta_table', count(*) FROM meta_table
        ''')
        display(inventory)
        display(objects)
        files_by_year = query('''
            SELECT budget_year, count(*) AS files FROM v_source_file
            WHERE archive_depth = 0 AND budget_year IS NOT NULL
            GROUP BY budget_year ORDER BY budget_year
        ''')
        formats = query('''
            SELECT upper(ext) AS format, count(*) AS files FROM v_source_file
            GROUP BY ext ORDER BY files DESC, format
        ''').sort_values('files')
        fig, axes = plt.subplots(1, 2, figsize=(16, 5.5))
        bars = axes[0].bar(files_by_year['budget_year'].astype(str), files_by_year['files'], color=COLORS['blue'])
        axes[0].bar_label(bars, padding=3, fontsize=8)
        axes[0].set(title=PLOT['files_title'], xlabel=PLOT['files_x'], ylabel=PLOT['files_y'])
        axes[0].tick_params(axis='x', rotation=55)
        axes[0].set_ylim(0, files_by_year['files'].max() * 1.15)
        polish(axes[0])
        bars = axes[1].barh(formats['format'], formats['files'], color=COLORS['teal'])
        axes[1].bar_label(bars, padding=3)
        axes[1].set(title=PLOT['formats_title'], xlabel=PLOT['formats_x'], ylabel=PLOT['formats_y'])
        axes[1].set_xlim(0, formats['files'].max() * 1.15)
        polish(axes[1], 'x')
        fig.tight_layout()
        plt.show()
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["titles"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        titles = query('''
            SELECT budget_year, is_draft, title_hy, title_en, title_ru, family, website_languages
            FROM v_source_file WHERE archive_depth = 0 AND ext NOT IN ('zip', 'rar', '7z')
            ORDER BY budget_year NULLS LAST, family, original_filename LIMIT 20
        ''')
        translations = query('''
            SELECT source_lang, source_text, hy, en, ru, method, reviewed, is_core
            FROM translation ORDER BY is_core DESC, source_lang, source_text LIMIT 20
        ''')
        translation_scope = query('''
            SELECT is_core, count(*) AS labels,
                   count(*) FILTER (hy IS NOT NULL AND en IS NOT NULL AND ru IS NOT NULL) AS complete
            FROM translation GROUP BY is_core ORDER BY is_core DESC
        ''')
        display(titles)
        display(translation_scope)
        display(translations)
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["numbers"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        numeric_coverage = query('''
            SELECT unit_code, value_kind, count(*) AS observations,
                   count(value_amd) AS with_amd_conversion, count(DISTINCT file_id) AS files
            FROM v_budget_observation GROUP BY ALL ORDER BY observations DESC
        ''')
        display(numeric_coverage)
        observations_by_year = query('''
            SELECT budget_year, count(*) / 1e6 AS observations_millions FROM budget_observation
            WHERE budget_year IS NOT NULL GROUP BY budget_year ORDER BY budget_year
        ''')
        kind_counts = query('''
            SELECT value_kind, count(*) AS observations FROM budget_observation
            GROUP BY value_kind ORDER BY observations
        ''')
        fig, axes = plt.subplots(1, 2, figsize=(16, 5.5))
        bars = axes[0].bar(observations_by_year['budget_year'].astype(str), observations_by_year['observations_millions'],
                           color=COLORS['blue'])
        axes[0].bar_label(bars, labels=[f'{value:.1f}' for value in observations_by_year['observations_millions']],
                          padding=3, fontsize=8)
        axes[0].set(title=PLOT['observations_title'], xlabel=PLOT['observations_x'], ylabel=PLOT['observations_y'])
        axes[0].tick_params(axis='x', rotation=55)
        axes[0].set_ylim(0, observations_by_year['observations_millions'].max() * 1.15)
        polish(axes[0])
        bars = axes[1].barh(kind_counts['value_kind'], kind_counts['observations'], color=COLORS['orange'])
        axes[1].bar_label(bars, labels=[f'{value:,}' for value in kind_counts['observations']], padding=4)
        axes[1].set_xscale('log')
        axes[1].set(title=PLOT['kinds_title'], xlabel=PLOT['kinds_x'], ylabel=PLOT['kinds_y'])
        polish(axes[1], 'x')
        fig.tight_layout()
        plt.show()
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["series"]))
    cells.append(nbformat.v4.new_code_cell(code(f"""
        trend = query('''
            WITH coverage AS (
                SELECT row_text_id, column_text_id, unit_code,
                       count(DISTINCT budget_year) AS years, bool_or(is_total) AS has_total
                FROM v_budget_observation
                WHERE value_kind = 'amount' AND value_amd IS NOT NULL AND NOT is_duplicate
                  AND budget_year IS NOT NULL AND NOT is_draft AND row_text_id IS NOT NULL
                GROUP BY ALL
            ), choice AS (
                SELECT * FROM coverage
                ORDER BY has_total DESC, years DESC, row_text_id, column_text_id LIMIT 1
            ), matched AS (
                SELECT o.* FROM v_budget_observation o JOIN choice c
                  ON o.row_text_id IS NOT DISTINCT FROM c.row_text_id
                 AND o.column_text_id IS NOT DISTINCT FROM c.column_text_id
                 AND o.unit_code = c.unit_code
                WHERE o.value_kind = 'amount' AND o.value_amd IS NOT NULL AND NOT o.is_duplicate
                  AND o.budget_year IS NOT NULL AND NOT o.is_draft
            )
            SELECT budget_year, max(value_amd) / 1e9 AS value_billion_amd,
                   count(*) AS source_rows, count(DISTINCT file_id) AS source_files,
                   any_value(row_label_original) AS row_label_original,
                   any_value(column_label_original) AS column_label_original,
                   any_value(row_label_{lang}) AS row_label
            FROM matched GROUP BY budget_year ORDER BY budget_year
        ''')
        if trend.empty:
            raise RuntimeError('No recurring monetary series was found')
        display(trend)
        fig, ax = plt.subplots()
        ax.plot(trend['budget_year'], trend['value_billion_amd'], color=COLORS['blue'], marker='o', linewidth=2.2)
        ax.fill_between(trend['budget_year'], trend['value_billion_amd'], alpha=0.10, color=COLORS['blue'])
        ax.set(title=PLOT['series_title'], xlabel=PLOT['series_x'], ylabel=PLOT['series_y'])
        ax.set_xticks(trend['budget_year'])
        ax.tick_params(axis='x', rotation=55)
        polish(ax)
        fig.tight_layout()
        plt.show()
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["anomalies"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        trend['yoy_pct'] = trend['value_billion_amd'].pct_change(fill_method=None) * 100
        trend.loc[trend['budget_year'].diff() != 1, 'yoy_pct'] = float('nan')
        changes = trend['yoy_pct'].dropna()
        q1, q3 = changes.quantile([0.25, 0.75])
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        trend['is_anomaly'] = trend['yoy_pct'].lt(lower) | trend['yoy_pct'].gt(upper)
        anomalies = trend[trend['is_anomaly']].copy()
        display(trend[['budget_year', 'value_billion_amd', 'yoy_pct', 'source_rows', 'source_files', 'is_anomaly']])
        display(anomalies[['budget_year', 'value_billion_amd', 'yoy_pct', 'row_label_original', 'source_rows']])
        fig, ax = plt.subplots()
        ax.plot(trend['budget_year'], trend['value_billion_amd'], color=COLORS['blue'], marker='o', linewidth=2.2)
        ax.scatter(anomalies['budget_year'], anomalies['value_billion_amd'], s=100, color=COLORS['red'],
                   edgecolor='white', linewidth=1.2, zorder=3, label=PLOT['anomaly_label'])
        for row in anomalies.itertuples():
            ax.annotate(f'{row.yoy_pct:+.1f}%', (row.budget_year, row.value_billion_amd),
                        xytext=(0, 12), textcoords='offset points', ha='center', color=COLORS['red'], fontweight='bold')
        ax.set(title=PLOT['anomaly_title'], xlabel=PLOT['series_x'], ylabel=PLOT['series_y'])
        ax.set_xticks(trend['budget_year'])
        ax.tick_params(axis='x', rotation=55)
        ax.legend(frameon=False)
        polish(ax)
        fig.tight_layout()
        plt.show()
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["negative"]))
    cells.append(nbformat.v4.new_code_cell(code(f"""
        negative_by_year = query('''
            SELECT budget_year, count(*) AS negative_amounts, count(DISTINCT file_id) AS files
            FROM budget_observation
            WHERE value_kind = 'amount' AND value < 0 AND budget_year IS NOT NULL AND NOT is_draft
            GROUP BY budget_year ORDER BY budget_year
        ''')
        latest_negative_year = query('''
            SELECT max(budget_year) FROM budget_observation
            WHERE value_kind = 'amount' AND value < 0 AND NOT is_draft
        ''').iloc[0, 0]
        negative_examples = query('''
            SELECT budget_year, row_label_{lang} AS row_label, row_label_original, value, value_amd,
                   unit_code, original_filename, url
            FROM v_budget_observation
            WHERE value_kind = 'amount' AND value < 0 AND budget_year = ? AND NOT is_draft
            ORDER BY abs(value_amd) DESC NULLS LAST LIMIT 10
        ''', [int(latest_negative_year)])
        display(negative_examples)
        negative_recent = negative_by_year[negative_by_year['budget_year'] >= 2018]
        fig, axes = plt.subplots(1, 2, figsize=(16, 5.5))
        bars = axes[0].bar(negative_by_year['budget_year'].astype(str), negative_by_year['negative_amounts'], color=COLORS['orange'])
        axes[0].bar_label(bars, padding=3, fontsize=8)
        axes[0].set(title=PLOT['negative_title'], xlabel=PLOT['negative_x'], ylabel=PLOT['negative_y'])
        axes[0].tick_params(axis='x', rotation=55)
        axes[0].set_ylim(0, negative_by_year['negative_amounts'].max() * 1.15)
        polish(axes[0])
        bars = axes[1].bar(negative_recent['budget_year'].astype(str), negative_recent['negative_amounts'], color=COLORS['purple'])
        axes[1].bar_label(bars, padding=3, fontsize=9)
        axes[1].set(title=PLOT['negative_recent_title'], xlabel=PLOT['negative_x'], ylabel=PLOT['negative_y'])
        axes[1].tick_params(axis='x', rotation=55)
        axes[1].set_ylim(0, negative_recent['negative_amounts'].max() * 1.18)
        polish(axes[1])
        fig.tight_layout()
        plt.show()
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["percent"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        percentages = query(f'''
            WITH latest AS (
                SELECT max(budget_year) AS year FROM budget_observation
                WHERE value_kind = 'percentage' AND NOT is_draft
            )
            SELECT budget_year, {ROW} AS row_label, {COLUMN} AS column_label,
                   value, unit_code, original_filename, url
            FROM v_budget_observation WHERE value_kind = 'percentage' AND NOT is_draft
              AND budget_year = (SELECT year FROM latest)
            ORDER BY abs(value) DESC LIMIT 20
        ''')
        percentage_distribution = query('''
            SELECT value FROM budget_observation
            WHERE value_kind = 'percentage' AND NOT is_draft AND value BETWEEN 0 AND 100
              AND budget_year = (SELECT max(budget_year) FROM budget_observation WHERE value_kind = 'percentage' AND NOT is_draft)
        ''')
        display(percentages)
        fig, ax = plt.subplots()
        ax.hist(percentage_distribution['value'], bins=20, color=COLORS['purple'], edgecolor='white')
        ax.set(title=PLOT['percent_title'], xlabel=PLOT['percent_x'], ylabel=PLOT['percent_y'])
        polish(ax)
        fig.tight_layout()
        plt.show()
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["communities"]))
    cells.append(nbformat.v4.new_code_cell(code(f"""
        dotations = query('''
            SELECT budget_year, marz_name_{lang} AS marz, round(amount_amd / 1e9, 2) AS billion_amd
            FROM v_marz_transfer_annual
            WHERE transfer_type = 'equalization_dotation' AND budget_year IN (2008, 2012, 2016, 2020, 2024, 2026)
        ''')
        display(dotations.pivot(index='marz', columns='budget_year', values='billion_amd'))
        latest_dotations = query('''
            SELECT marz_name_{lang} AS marz, community_name_{lang} AS community, community_name_hy,
                   round(amount_amd / 1e6, 1) AS million_amd, n_sources, original_filename
            FROM v_community_transfer_annual
            WHERE transfer_type = 'equalization_dotation'
              AND budget_year = (SELECT max(budget_year) FROM v_community_transfer_annual
                                 WHERE transfer_type = 'equalization_dotation' AND NOT is_draft)
            ORDER BY amount_amd DESC LIMIT 15
        ''')
        display(latest_dotations)
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["text"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        search_term = PLOT['search_term']
        narrative = query('''
            SELECT budget_year, source_lang, source_location,
                   substring(text, 1, 600) AS matching_text,
                   original_filename, url
            FROM v_text_block WHERE text ILIKE '%' || ? || '%'
            ORDER BY budget_year DESC NULLS LAST, original_filename, block_index LIMIT 20
        ''', [search_term])
        narrative
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["lineage"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        lineage = query('''
            SELECT o.budget_year, o.value, o.value_amd,
                   r.cell_ref, r.value_text, r.value_number, r.formula,
                   t.table_name, t.source_location, o.original_filename, o.archive_path, o.url, o.local_path
            FROM v_budget_observation o
            JOIN raw_cell r USING (file_id, table_index, row_num, col_num)
            JOIN meta_table t USING (file_id, table_index)
            WHERE o.value_kind = 'amount' ORDER BY o.budget_year DESC NULLS LAST, o.file_id LIMIT 10
        ''')
        lineage
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["quality"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        quality = query('SELECT * FROM qc_summary ORDER BY check_name')
        parsing = query('''
            SELECT parse_status, count(*) AS files FROM v_source_file
            WHERE ext NOT IN ('zip', 'rar', '7z') GROUP BY parse_status ORDER BY parse_status
        ''')
        display(quality)
        display(parsing)
    """)))
    cells.append(nbformat.v4.new_markdown_cell(text["custom"]))
    cells.append(nbformat.v4.new_code_cell(code("""
        label_search = PLOT['label_search']
        matching_labels = query(f'''
            SELECT DISTINCT {ROW} AS row_label, {COLUMN} AS column_label,
                   unit_code, count(*) AS observations
            FROM v_budget_observation
            WHERE {ROW} ILIKE '%' || ? || '%'
            GROUP BY ALL ORDER BY observations DESC LIMIT 20
        ''', [label_search])
        display(matching_labels)
        con.close()
        print(PLOT['closed'])
    """)))
    return notebook


def main() -> None:
    for lang in TEXT:
        path = ROOT / "docs" / lang / "examples.ipynb"
        path.parent.mkdir(parents=True, exist_ok=True)
        nbformat.write(build_notebook(lang), path)
        print(f"Generated {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
