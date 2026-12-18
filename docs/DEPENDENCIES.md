# Зависимости и проверка источников

## Решение от 17 декабря 2026 года

Используем библиотеки владельцев проектов там, где они поддерживают целевую платформу. Python работает в изолированном режиме. Для зависимостей рабочего стола применяем штатную [проверку хешей pip](https://pip.pypa.io/en/stable/topics/secure-installs/), отдельный каталог и установку без разрешения новых зависимостей. В сеть при отсутствии локального архива обращаемся через официальный индекс PyPI. Привилегированная служба не импортирует Qt и не обрабатывает изображения. Ключи и настройки SSH отделены от сборки.

| Назначение | Источник и способ использования |
| --- | --- |
| Интерфейс | [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/6.11.3/) и [Shiboken](https://pypi.org/project/shiboken6/6.11.3/) версии 6.11.3. Linux ARM64 с glibc 2.39, для внеэкранных проверок также Linux x86-64. Qt Quick Controls, динамические библиотеки. |
| Разбор DNS и имён | [dnspython 2.9.2](https://pypi.org/project/dnspython/2.9.2/), [idna 3.22](https://pypi.org/project/idna/3.22/) и [google-re2 1.1.20261208](https://pypi.org/project/google-re2/1.1.20261208/). |
| Каталог GeoSite | Проект [V2Fly](https://github.com/v2fly/domain-list-community) публикует данные и генератор. Берём официальный plain YAML с фиксированным хешем, используем безопасный загрузчик PyYAML и RE2. Сохраняем уведомление MIT. |
| Блокировка | [AdGuard Home v1.0.2](https://github.com/AdguardTeam/AdGuardHome/releases/tag/v1.0.2) использует [официальный движок](https://github.com/AdguardTeam/urlfilter). Списки и планировщик обновлений обслуживает сам сервис. [Adblock Plus Core](https://github.com/adblockplus/adblockpluscore) работает на уровне браузера и требует другого окружения. |
| Маршрутизация | [Podkop](https://github.com/itdoginfo/podkop) предназначен для OpenWrt. [Zapret](https://github.com/bol-van/zapret) включает собственные сетевые программы. Встроенной библиотеки для управления нашим TUN через Python у них не обнаружено. Используются форматы списков и подход к разделению, без сторонних скриптов и модификации пакетов. |
| QR | [python-qrcode](https://github.com/lincolnloop/python-qrcode) и [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp/tree/master/wrappers/python). Формат приложения и размер изображения проверяются отдельно. |
| Значки и шрифт | [lucide-static 1.93.0](https://lucide.dev/guide/static) из официального npm с проверенными SHA-512 и SHA-256. Извлекаются только перечисленные SVG и лицензия ISC с уведомлением MIT для Feather. Скрипты npm не запускаются. [Onest](https://github.com/google/fonts/tree/main/ofl/onest) поставляется с OFL. |
| Транспорт | Официальные архивы [OpenSSL](https://github.com/openssl/openssl/releases/tag/openssl-3.5.10) и [gost-engine](https://github.com/gost-engine/engine/releases/tag/v3.0.5) с SHA-256 в скрипте сборки. |
| Приложения в обход VPN | Системный пакет Ubuntu `python3-gi` и [GIO AppInfo.launch](https://docs.gtk.org/gio/method.AppInfo.launch.html) для запуска выбранного приложения из каталога рабочего стола. Условия и ограничения приведены в [описании запуска](APPLICATIONS.md). |
| Поиск секретов | [Gitleaks 8.30.1](https://github.com/gitleaks/gitleaks/releases/expanded_assets/v8.30.1) для локальной проверки перед коммитом и публикацией. В состав VPN не входит. |

## Проверено и ограничения

- Сверены имена, версии, контрольные суммы колёс для ARM64 и признаки отзыва в PyPI. В метаданных этих версий список известных уязвимостей был пуст. Проверены файлы RECORD, пути, отсутствие .pth и sitecustomize в выбранных пакетах. Исходные архивы не запускались для проверки.
- Выборочно изучены сборочные файлы и участки загрузки модулей PySide и Shiboken, разбор ответов dnspython, нормализация idna, привязки RE2 и ZXing, генерация QR. Консольная утилита qrcode поддерживает динамический импорт. Клиент использует фиксированный библиотечный интерфейс.
- PyPI предоставил сведения о публикации из репозиториев google/re2, rthalley/dnspython, kjd/idna и zxing-cpp/zxing-cpp. Для PySide6 Essentials, Shiboken и qrcode аттестации PyPI не обнаружены. Независимая криптографическая проверка подписей аттестаций и полный аудит нативного кода не проводились.
- Суммы архивов AdGuard Home для amd64 и arm64 сверены с полем digest официального релиза. В рабочей конфигурации на VPS используется amd64. Обновляемые доменные списки не исполняются. Содержимое списков меняется, возможны ложные срабатывания.
- Для локальной проверки истории и отслеживаемых файлов на Windows изучены команды Gitleaks для Git и каталога. У архива `gitleaks_8.30.1_windows_x64.zip` сверена SHA-256 `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e`. Отдельная проверка аттестации сборки не проводилась. Результаты скрывают значения совпадений. Сканер может пропустить секреты нестандартного формата.
- При замене версии повторить проверки источника и кода, сверить опубликованные уязвимости и лицензии. Отдельно проверить целевой пакет, запуск и откат на тестовой машине. При ошибке повторить сборку на предыдущем проверенном коммите с его lock-файлами. Не заменять хеш результатом произвольной загрузки.

## Проверка перед первым выпуском

18 декабря 2026 года для [выпуска 0.1.0](https://github.com/adugin/demenzia/releases/tag/v0.1.0) из коммита `9384bd0` сопоставили версии с сообщениями разработчиков. В архив вошли только исходники. Перед каждой новой поставкой повторите проверку для фактического состава, в том числе для системных пакетов и вложенных компонентов.

- В [OpenSSL 3.5.10](https://github.com/openssl/openssl/releases/tag/openssl-3.5.10) вошли исправления из [перечня уязвимостей ветки 3.5](https://mirror.openssl-library.org/news/vulnerabilities-3.5/). Для [gost-engine 3.0.5](https://github.com/gost-engine/engine/releases/tag/v3.0.5) разработчики указывают исправление [GHSA-c92j-m65q-j326](https://github.com/gost-engine/engine/security/advisories/GHSA-c92j-m65q-j326).
- Разработчики [AdGuard Home v1.0.2](https://github.com/AdguardTeam/AdGuardHome/releases/tag/v1.0.2) сообщают о защите от сбоя, описанного в [GHSA-8xv2-p3c9-j63f](https://github.com/AdguardTeam/golibs/security/advisories/GHSA-8xv2-p3c9-j63f). На момент проверки в карточке самой библиотеки golibs исправленная версия не указана. При пересборке нужно отдельно сверить выбранные зависимости и внесённое исправление.
- Для [PySide6 Essentials 6.11.3](https://pypi.org/project/PySide6-Essentials/6.11.3/) проверили уведомления Qt об [XML и QDom](https://www.qt.io/blog/security-advisory-cve-2026-15037-xml-injection), [NFC](https://www.qt.io/blog/security-advisory-cve-2026-120973-qt), [обработке ответов HTTP](https://www.qt.io/blog/security-issue-cve-2026-116337), [VectorImage](https://www.qt.io/blog/security-advisory-cve-2026-123706-qt) и [Multimedia](https://www.qt.io/blog/security-advisory-cve-2026-118968-denial-of-service-vulnerability-in-wav-audio-decoding-impacts-qt). В проверенных сценариях на x86-64 загружались Qt Network, Qml, Quick и Svg. Загрузки Xml, NFC, QuickVectorImage и Multimedia в этом процессе не наблюдали. В коде клиента Qt Network обслуживает локальные сокеты. Интерфейс загружает значки из ресурсов и показывает QR-коды, сформированные клиентом. Для проверки внешнего адреса используется curl. В изученных путях не нашли обращений к затронутым API с недоверенными данными. Это выборочная [проверка приложения](SMOKE-2026-12-18.md), часть модулей присутствует в самом пакете PySide.
- По [сообщению разработчиков Qt](https://www.qt.io/blog/qt-6.11.3-released), версия 6.11.3 завершает ветку 6.11. При следующем обновлении проверьте переход на поддерживаемую ветку и повторите проверки на обеих архитектурах.
- Для публичной бинарной поставки отдельно проверьте фактический набор модулей, [условия Qt](https://www.qt.io/development/open-source-lgpl-obligations), [лицензию AdGuard Home](https://github.com/AdguardTeam/AdGuardHome/blob/master/LICENSE.txt), тексты лицензий, уведомления и доступность соответствующих исходников.

## Предупреждение при сборке ГОСТ

В сборке OpenSSL 3.5.10 и [gost-engine 3.0.5](https://github.com/gost-engine/engine/releases/tag/v3.0.5) на Ubuntu x86-64 [gost_lcl.h](https://github.com/gost-engine/engine/blob/v3.0.5/gost_lcl.h) предупреждает об отсутствии `EVP_CTRL_SET_TLSTREE_PARAMS`. В заголовке этот параметр связан с расширением для ГОСТ в TLS 1.3. Сборка использует ENGINE, поставщик GOST provider выключен. Не подавляйте предупреждение и не применяйте сторонний патч ради его удаления.

Профили `kuz` и `magma` ограничены TLS 1.2 с `GOST2012-KUZNYECHIK-KUZNYECHIKOMAC` и `GOST2012-MAGMA-MAGMAOMAC`. [Транспорт](../shared/native/transport.c) проверяет согласованные версию и шифр. Для этой пары библиотек локальный тест выполнил взаимную аутентификацию и обмен пакетами обоих профилей. Гибридные профили используют TLS 1.3 без ГОСТ. Перед выпуском повторите `bash scripts/check-native.sh` на каждой заявленной архитектуре. Работа ГОСТ в TLS 1.3 и других сочетаний библиотек здесь не подтверждается.

## Инструменты разработки

Инструменты этого раздела не входят в VPN и серверный пакет. Зависимости разработчика обновляйте отдельно от рабочих библиотек. Для отката восстановите предыдущие файлы фиксации версий из проверенного коммита, создайте чистое виртуальное окружение, верните предыдущий бинарный файл сканера и повторите [полную проверку](QUALITY.md#полная-локальная-проверка).

- [pytest 9.2.0](https://pypi.org/project/pytest/9.2.0/) и [Ruff 0.17.8](https://pypi.org/project/ruff/0.17.8/) устанавливаются из [списка с SHA-256](../tools/requirements.txt) вместе с обязательными зависимостями pytest. Для Python 3.12 предусмотрены колёса Linux ARM64, Linux x86-64 и Windows x86-64. Сверены метаданные PyPI, отметки об удалении, объявления об уязвимостях и состав выбранных колёс. Выборочно изучены загрузка pytest, обработка плагинов и точки входа. Используем только готовые колёса с проверкой хешей. На Linux дополнительно проверены состав и RECORD колёс клиентских зависимостей x86-64.
- [Pyright 1.1.414](https://www.npmjs.com/package/pyright/v/1.1.414) поставляется [Microsoft](https://github.com/microsoft/pyright). В [lock-файле](../tools/package-lock.json) закреплены официальный адрес и SHA-512. Проверены соответствие владельцу, метаданные, точка входа, установочные сценарии и целостность архива. При установке отключены скрипты и необязательные зависимости, в частности macOS-модуль fsevents. Во время проверки по версии в [OSV](https://osv.dev/) совпадений для Pyright не найдено.
- Git, ShellCheck, systemd, компилятор C, санитайзеры и системный Python предоставляет Ubuntu. Нужен qmllint из той же версии Qt, что и клиент. Свежие уведомления об уязвимостях проверяйте перед выпуском и при каждой смене зависимости. Проверка состава дистрибутива и выборочное чтение кода не заменяют полный аудит.

Контрольные суммы архивов [официального выпуска Gitleaks 8.30.1](https://github.com/gitleaks/gitleaks/releases/expanded_assets/v8.30.1) для установки по [инструкции QA](QUALITY.md#защита-коммитов-и-проверка-истории) приведены ниже.

| Архив | SHA-256 |
| --- | --- |
| `gitleaks_8.30.1_windows_x64.zip` | `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e` |
| `gitleaks_8.30.1_linux_x64.tar.gz` | `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` |
| `gitleaks_8.30.1_linux_arm64.tar.gz` | `e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080` |
