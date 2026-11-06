# Зависимости процесса / Process dependencies

## Русский

Процесс объявляет обязательные ID в `required_packages`, пакет — в
`package.yaml:dependencies`. Совместимые версии, обязательные ресурсы и каталог
компонентных платформ находятся непосредственно в Process YAML:
`parameters.joomla_content_management.dependencies`. Это поддерживаемые параметры
PF: определение процесса закрепляется, параметры входят в неизменяемую капсулу
Work. Не добавляйте выдуманное верхнеуровневое поле требований в схему процесса.
`bundle.json` повторяет базовые зависимости для штатного сервера обновлений;
проверка пакета отклоняет расхождения с декларацией процесса.

Базовые пакеты — `joomla.rest-api.documentation` и `joomla.rest-api.common`
версий `>=1.1.0 <2.0.0`. Обязательны `documentation:rest-api-docs` с полным
префиксом пакета и версией установленной Joomla, а также
`joomla.rest-api.common:common-contract`. Версия ресурса common-contract
отличается от версии пакета и не обязана совпадать с ней.

Порядок работы агента:

1. Получить действующий контекст штатным PF CLI/MCP, проверить свежесть и
   readiness. Прочитать требования закреплённого процесса, выбранную
   специализацию, итоговые платформы, пакеты и ресурсы с происхождением.
2. При онбординге подтвердить весь состав ядра установленной Joomla. По
   умолчанию подготовить все эти субплатформы, сохранив явные исключения
   оператора. `com_content`, `com_media`, `com_modules` — начальная обязательная
   проверка состава, а не закрытый список ядра. Каталог процесса содержит ID
   общих контрактов без привязки к роли агента. Проверить их в реестре, повторно
   использовать существующие; фактические ID проекта брать из проверенного
   профиля. Если компонента нет в каталоге, сначала разрешить его контракт.
3. Выполнить `tools/check_dependencies.py` по проверенной проекции
   `context.schema.json` и профилю. В действующем Work передать `--capsule` с его
   проверенной неизменяемой капсулой: требования читаются из закреплённых
   параметров, даже если установленный пакет позднее обновился. Такой же параметр
   поддерживает `tools/policy.py`. Без капсулы проверка читает декларацию пакета
   для предварительной настройки. В `packages` записывать фактические версии
   выбранных пакетов по разрешённым PF манифестам, а не ограничения версий из
   knowledge_stack. В `resources` — реально разрешённые ресурсы и их версии/хеши.
   Специализация или наследование удовлетворяют требованиям: отдельная прямая
   запись в проекте не требуется. Для онбординга передать весь проверенный набор
   ядра; без `--components` проверяется только начальная тройка. Перед записью
   передать компоненты операции, включая com_media для загрузки изображений.
4. Для каждого дефицита проверить штатный каталог PF. `package_not_selected`
   означает отсутствие в выбранном контексте, а не доказанное отсутствие на
   устройстве. Совместимый установленный пакет подключить; отсутствующий
   установить; неподходящий обновить/выбрать совместимую версию. Использовать
   существующие разрешённые операции PF и источники пакетов. Установка пакета,
   выбор ресурса и привязка платформы — отдельные действия. Для служебного
   компонента без REST-пакета не придумывать контракт или маршрут.
5. Выполнить разрешённую настройку самостоятельно. Если не хватает полномочий,
   источника или операции установки, вернуть точные ID, требуемые/фактические
   версии и действие оператора. Новых универсальных согласований не вводить.
6. Обновить проектный контекст штатно, проверить свежесть, получить новый Work/
   governed successor и разрешить нужные ресурсы его точными селекторами.
   Существующая капсула неизменяема. Сохранить согласования неизменённого текста.

Пример команды для материала с загрузкой изображений:

```text
python tools/check_dependencies.py --capsule <verified-work-capsule.yaml> --context <verified-context.json> --profile <site-profile.json> --components com_content com_media --required-component com_content --required-component com_media
```

Для полного онбординга перечислить подтверждённые компоненты ядра после
`--components`; `--exclude-component com_modules` допустим только при
соответствующем исключении оператора. Нельзя исключить компонент текущей операции
и продолжить работу с ним: передать его также через `--required-component`.
Результат содержит все дефициты, ID, ограничения и
требуемые действия. Код выхода 0 означает готовность только зависимостей; 1 —
блокировку. Инструмент читает данные, не устанавливает пакеты и не меняет PF.

Автоматическое включение знаний только по `required_packages` не предполагается:
нынешняя проверенная версия PF не обеспечивает такую полную цепочку сама.
Требования передаются через стандартные параметры, а агент выполняет описанный
порядок штатными средствами. Источник знаний:
[pf-joomla-rest-api-knowledge](https://github.com/WebTolk/pf-joomla-rest-api-knowledge).

## English

The process declares mandatory package IDs in `required_packages`; the pack
declares them in `package.yaml:dependencies`. Compatible versions, required
resources and the component platform catalog are declared in the Process YAML
under `parameters.joomla_content_management.dependencies`. PF supports these
parameters and includes the pinned process values in the immutable Work context.
Do not invent a top-level process requirement field. `bundle.json` repeats the
base dependencies for the native updater; package validation rejects drift.

The base knowledge packages are `joomla.rest-api.documentation` and
`joomla.rest-api.common`, both `>=1.1.0 <2.0.0`. Select
`joomla.rest-api.documentation:rest-api-docs` for the deployed Joomla version and
`joomla.rest-api.common:common-contract`. A resource version is independent of its
package version.

Agent startup:

1. Obtain and check the current PF context through the existing native CLI/MCP.
   Read the pinned requirements and effective specialization, platforms, packages,
   resources and their provenance.
2. Verify the deployed Joomla core inventory. Prepare all verified core
   subplatforms by default, preserving explicit operator exclusions. The bootstrap
   content/media/modules trio is a minimum discovery list. Verify catalog IDs in
   the actual registry and reuse existing role-independent contracts. Use verified
   profile bindings for different existing platform IDs. Resolve an unknown core
   component's contract before adding a catalog mapping.
3. Run `tools/check_dependencies.py` against a verified `context.schema.json`
   projection and site profile. During a Work pass its verified immutable capsule
   with `--capsule` to read pinned requirements even if the installed pack changes.
   `tools/policy.py` accepts the same option. Without a capsule, requirements come
   from the installed pack for preliminary setup. Record actual selected package versions from
   PF-resolved manifests, never version constraints as installed versions. Record
   resolved resource versions and hashes. Inherited/specialization bindings count;
   duplicate direct project declarations are unnecessary. Pass the complete core
   inventory for onboarding; omitting `--components` checks only the bootstrap
   trio. Before writes, check the operation's components, including com_media for
   image uploads.
4. Resolve every gap using the native PF catalog. An unselected package may
   already be installed: bind a compatible installed package, install an absent
   one, or update/select a compatible version. Use authorized native operations
   and package sources. Installation, resource selection and platform binding are
   separate actions. Do not invent REST contracts for service components.
5. Perform authorized setup automatically. If authority, a source or an operation
   is unavailable, return exact IDs, required/current versions and operator action.
   Do not introduce additional blanket approval steps.
6. Refresh and check context through PF, obtain a new governed Work/successor and
   resolve resources with its exact selectors. Preserve immutable capsules and
   approvals for unchanged content.

The command above checks an article with image uploads. For onboarding pass every
verified core component. `--exclude-component` requires an existing operator
exclusion and cannot exempt a component used by the current operation; pass used
components with `--required-component` too. Exit 0
means dependencies only are ready; exit 1 reports all detected gaps. The checker
is read only; it neither installs packages nor changes PF.

The currently verified PF version does not automatically complete dependency
installation and resource binding from `required_packages` alone. Standard
parameters deliver the requirements; the agent follows this procedure using
native PF operations. This package adds no executor or PF core modifications.
