# 01. `strict=true` не проверяет значения параметров

**Статус:** воспроизводится · деньги списываются · проверено на dry-run и на проде
**Дата проверки:** 2026-07-28

## Что обещано

Документация, раздел «Strict-mode — защита от лишних списаний»:

> По умолчанию `/generate` берёт только релевантные поля, а лишние молча отбрасывает. Чтобы поймать ошибку ДО списания, передайте `strict=true`.

`getting_started.golden_rules` из `/capabilities`:

> Use `strict=true` and/or `/generate/estimate` to avoid paying for malformed requests.

## Что происходит на самом деле

Проверяется **имя** поля. **Значение** не проверяется ни против `enums`, ни против допустимого набора.

### Dry-run (бесплатно)

```bash
# значение вне enum модели (её enum: 1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, auto)
curl -X POST "$BASE/generate/estimate" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"type":"image","model":"nano-banana-2-lite","prompt":"a circle","aspect_ratio":"16:9","strict":true}'
# -> valid: true, rejected: [], warnings: []

# заведомо мусорное значение
  -d '{"type":"image","model":"nano-banana-2-lite","prompt":"a circle","aspect_ratio":"полная-чушь-42","strict":true}'
# -> valid: true

# контроль: неизвестное ИМЯ поля отклоняется корректно
  -d '{"type":"image","model":"nano-banana-2-lite","prompt":"a circle","totally_unknown_field":1,"strict":true}'
# -> valid: false, rejected: ["totally_unknown_field"]
```

### На проде (деньги списаны)

```bash
curl -X POST "$BASE/generate" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"type":"video","model":"grok-ttv","prompt":"a red apple rotating slowly",
       "duration":5,"resolution":"4320p","aspect_ratio":"16:9","strict":true}'
```

`resolution: "4320p"` отсутствует в `enums.resolution` модели (`["480p","720p"]`).

Результат: `status: complete`, **списано 36 ₽**, файл `1280x720` — параметр молча выброшен.
Артефакт: [`evidence/video_resolution_4320p_returned_720p.mp4`](../evidence/video_resolution_4320p_returned_720p.mp4), `generation_id: 25886`.

То же с озвучкой: `style: "СуперГолос-Которого-Нет"` при `enums.style: ["Deadpan","Whisper","Newscaster"]` — прошло, 13 ₽, `generation_id: 25888`.

## Отдельно: числовые границы общие, а не по модели

```bash
-d '{"type":"video","model":"grok-ttv","prompt":"a cat","duration":900,"strict":true}'
# -> 422 "Поле duration не должно быть больше 60."
```

Проверка есть, но граница `60` — общая, тогда как `limits.duration` у `grok-ttv` = `"1-15s"`. Запрос на 30 секунд пройдёт валидацию, хотя модель столько не умеет.

Длина промпта, наоборот, сверяется с моделью корректно:

```
"Prompt is too long: 3000 characters, model "z-image" accepts at most 1000."
```

## Почему это важнее, чем кажется

1. **Прямая потеря денег клиента.** Списание происходит за запрос, который сам API объявил валидным, а результат не соответствует заказу.
2. **Бьёт по автономным агентам сильнее всего.** Агент подставляет значения из своей логики. Опечатка или галлюцинация модели в одном поле не будет замечена никогда: `valid: true` → `complete` → результат молча другой.
3. **Противоречит собственному обещанию.** Клиент, следующий golden rule и включивший `strict`, считает себя защищённым.

## Как чинится

Все данные уже есть в `/capabilities`: у каждой модели заполнены `enums` и `limits`. Достаточно на входе `/generate` и `/generate/estimate` сверять значения полей с этими же справочниками и возвращать существующую ошибку:

```json
{
  "error": "unknown_or_incompatible_params",
  "model": "grok-ttv",
  "rejected": ["resolution"],
  "hint": "resolution=\"4320p\" is not allowed for this model. Allowed: 480p, 720p.",
  "valid_values": {"resolution": ["480p", "720p"]}
}
```

Плюс перенести числовые границы из общего правила в лимиты модели (`limits.duration`).

Без `strict` поведение стоит сохранить обратно совместимым — добавлять имя поля в существующий `ignored_params` с указанием причины.
