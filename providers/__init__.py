from providers import kluby, playtomic

PROVIDERS = {
    "kluby": kluby.fetch_slots,
    "playtomic": playtomic.fetch_slots,
}
