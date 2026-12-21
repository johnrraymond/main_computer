# Pantry MCEL app

Generic inventory app. Operations first: list items, shopping list from low
stock, expiring check, add item, adjust quantity, settings. Layout mapped
through `tools/mcel_pantry_layout_oracle.py`, authored before admission.
Quantities are integers; every write receipted. Backend is a stub contract:
host capability operations `listPantryItems`, `pantryShoppingList`,
`pantryExpiringItems`, `addPantryItem`, `adjustPantryQuantity`,
`updatePantrySettings` are not yet implemented host-side. Next proof:
dev-loop scenario with fake capability contracts scored against the oracle.
Not admitted to production navigation.

## Action interplay
- add-item -> inventory row appears; if quantity <= lowStockThreshold it also
  appears on shopping list (derived, never entered twice).
- adjust-quantity -> quantity changes; crossing threshold adds/removes
  shopping entry; reaching zero marks used up and adds to shopping.
- update-settings lowStockThreshold -> shopping list recomputes immediately;
  expiryWarningDays -> expiring view recomputes.
- Reads (list/shopping/expiring) never mutate; every write receipted and
  results region shows the receipt before lists refresh.
