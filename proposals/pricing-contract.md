# Предложение: единый контракт цены

Закрывает [находку 03](../findings/03-pricing-contract.md): цена выражена четырьмя формами, `/prices` не совпадает с каталогом.

## Одна форма вместо четырёх

```json
"grok-ttv": {
  "pricing": {
    "currency": "RUB",
    "base": 36,
    "unit": "generation",
    "modifiers": [
      {"param": "duration", "type": "tier",
       "tiers": [{"max": 5, "price": 36}, {"max": 10, "price": 196}, {"max": 15, "price": 316}]}
    ]
  }
}

"motion-control-720p": {
  "pricing": {
    "currency": "RUB",
    "base": 0,
    "unit": "second",
    "modifiers": [
      {"param": "video_duration", "type": "per_unit", "price": 15,
       "clamp": {"min": 3, "max": 30}, "rounding": "ceil"}
    ]
  }
}
```

Свойства формы: она машиночитаема без парсинга выражений, покрывает и тиры, и посекундную оплату, и фиксированную цену, и позволяет клиенту посчитать бюджет локально — без round-trip на каждый вариант.

`price`, `tier_prices`, `price_formula`, `per_second` при этом можно оставить как есть на переходный период: новая форма добавляется рядом, старые клиенты не ломаются.

## `/prices` как проекция каталога

Сейчас это отдельный источник, который разошёлся с каталогом на 14 моделей. Предложение: генерировать его из того же справочника, что и `/capabilities`, — тогда расхождение станет невозможным по построению.

## Тест синхронности

Короткий, ставится в CI, падает при расхождении:

```python
def test_catalog_and_prices_agree():
    caps = get("/capabilities")["models"]
    prices = get("/prices")["prices"]
    for kind, models in caps.items():
        for name, spec in models.items():
            assert name in prices[kind], f"{kind}/{name} есть в каталоге, нет в прайсе"
            assert spec["pricing"]["base"] == prices[kind][name]
    for kind, models in prices.items():
        for name in models:
            assert name in caps.get(kind, {}), f"{kind}/{name} есть в прайсе, нет в каталоге"

def test_estimate_matches_catalog():
    """Цена, посчитанная локально по pricing, совпадает с /generate/estimate."""
    for case in PRICING_CASES:                      # модель + параметры
        local = compute_price(catalog[case.model]["pricing"], case.params)
        assert local == post("/generate/estimate", case.body)["estimated_cost_rub"]
```

Второй тест ценен сам по себе: он проверяет, что объявленная цена совпадает с фактической. Именно этой проверки сейчас нет, из-за чего расхождение `grok-ttv` / `grok-ttv-10` (120 ₽ на одном заказе) никем не ловится.
