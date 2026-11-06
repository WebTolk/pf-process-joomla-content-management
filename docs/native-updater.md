# Обновления пакета через PF

Оформление повторяет пакет знаний
[Joomla REST API](https://github.com/WebTolk/pf-joomla-rest-api-knowledge):
`update_sites` в `package.yaml`, нормализованный manifest v1, версионированный ZIP
в GitHub Release и SHA-256. Здесь тип субъекта и артефакта — `process_package`.
Определение процесса, prompts, документация и контракты входят в payload;
исполнитель обновлений принадлежит PF.

Манифест сервера:
[updates/joomla-content-management.json](https://raw.githubusercontent.com/WebTolk/pf-process-joomla-content-management/main/updates/joomla-content-management.json).
В нём один субъект `processforge.official.joomla-content-management`, канал
`stable`, история `subjects[].versions[]`, URL ZIP, размер и SHA-256. В корне ZIP
находится `package.yaml`; ID, type и version совпадают с субъектом обновления.
Сам update manifest поставляется рядом с ZIP, чтобы не создавать цикл между
содержимым архива и его контрольной суммой.

Политика источника: `auto_check: true`, интервал 24 часа, уведомление оператора,
`auto_stage: false`, `auto_apply: false`, backup перед применением. Проверка
HTTPS и SHA-256 обязательна. Manifest не запускает планировщик или службу.
Физический `install_path`, авторизация для приватного GitHub и локальные
ограничения задаются принимающим PF. Доступы и машинные пути в пакет не входят.
Для установленного официального пакета путь и регистрация ресурсов должны
сохраняться при штатном обновлении PF; ZIP сам не меняет сторонние реестры.

Пример штатного цикла из установленного PF:

```text
python bin/pf.py update entity-sources rebuild --workplace <workplace>
python bin/pf.py update candidates refresh --workplace <workplace>
python bin/pf.py update candidates list --workplace <workplace>
python bin/pf.py update stage --workplace <workplace> --candidate <candidate-id>
python bin/pf.py update verify --workplace <workplace> --candidate <candidate-id>
python bin/pf.py update apply --workplace <workplace> --candidate <candidate-id> --confirm
```

Порядок обработки и исправления апдейтера определяет PF. Исторические результаты
проверок конкретной PF описаны в [install-update-testing.md](install-update-testing.md).
Они не заменяют корректное оформление пакета и не требуют собственного installer.

## Выпуск

1. Согласовать версии package, process и bundle, `released_at`, README и CHANGELOG.
2. Выполнить unit-тесты и `tools/check_package.py --pf-schemas <resolved-schemas>`.
3. Собрать `tools/build_release.py --version <version> --output <directory>
   --pf-schemas <resolved-schemas>`. Получаются ZIP, SHA256SUMS и JSON сервера;
   локальная копия JSON также обновляет `updates/`. Пока не публиковать её в main.
4. Проверить JSON штатной командой PF `update manifest validate --file <json>`.
5. Зафиксировать исходники, исключив ещё не опубликованный stable pointer.
   Создать GitHub Release тега v&lt;version&gt; с собранными ZIP, SHA256SUMS и JSON.
6. Скачать опубликованные артефакты и сверить SHA, ZIP payload и ID/type/version.
7. Только после этого зафиксировать и отправить JSON из `updates/` в main.

Опубликованные артефакты не пересобираются под тем же номером: изменение требует
новой версии. Переиздание первого 1.0.0 выполнено по явному указанию оператора;
до исправления GitHub Release и тег отсутствовали. Прежние локальные архивы
остались приватными доказательствами предыдущей проверки.

Для временной CI-сборки использовать `--validation-build`: JSON пишется только
в выходной каталог и не меняет публичный указатель. Разные реализации zlib
могут дать разные ZIP-байты; сверяется SHA именно опубликованного артефакта.
Версионные архивы и их история сохраняются. Полный handoff с записью контента
остаётся отдельной проверкой и этим оформлением обновлений не подтверждается.
