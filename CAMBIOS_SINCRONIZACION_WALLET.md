# Resumen de Modificaciones: Sincronización de Billetera (Wallet) y Portafolio

Este documento detalla todas las causas identificadas, soluciones aplicadas y pruebas desarrolladas para corregir el problema de desincronización entre las operaciones de compra/venta de acciones, la pantalla de **Billetera (Wallet)** y el **Resumen General de Cartera** en la pantalla principal.

---

## 1. Causas del Problema Detectadas

1. **Desincronización entre Sub-Billeteras y Portafolio Global (Backend)**:
   - Al registrar operaciones en `services/wallet.py`, las compras y ventas actualizaban el portafolio en `sub_wallets.spot.portfolio`, pero si el usuario tenía datos previos o desincronizados entre `portfolio` raíz y `sub_wallets`, las ventas fallaban con *"No tienes suficientes acciones"* al buscar en una sub-billetera vacía mientras el portafolio global sí tenía las acciones.
   - En `api/wallet.py` (`/wallet/info`), se consultaba únicamente `wallet.get("portfolio", {})` sin fallback a `sub_wallets.spot.portfolio`.

2. **Fallas al Vender Todo y Posiciones en Cero**:
   - Cuando se vendían todas las acciones de un activo, el activo quedaba con cantidad 0 o no se limpiaba en ambas estructuras de MongoDB, provocando que la API continuara devolviendo activos con `quantity: 0` y `pnl_abs: 0`.

3. **Vulnerabilidad a Valores Nulos de APIs de Precios**:
   - Si `get_stock_info(ticker)` devolvía `change: None` (caso frecuente al cerrar mercados o fallos momentáneos de Yahoo Finance), la función `/wallet/info` intentaba hacer `1 + (None / 100)`, causando un `TypeError` (HTTP 500) que impedía la carga de la billetera.

4. **Operaciones no Atómicas de Balance**:
   - La función `update_balance` ejecutaba dos llamadas `update_one` consecutivas para `sub_wallets.spot.balance` y `balance` global. Si la primera pasaba y la segunda no, o si la billetera aún no estaba creada, el saldo quedaba desfasado.

5. **Falta de Reactividad y Desincronización en el Frontend (Flutter)**:
   - **Navegación sin refresco**: Al comprar desde el detalle de la acción (`StockDetailScreen`) y presionar volver, ni el Dashboard ni la Wallet se actualizaban automáticamente.
   - **Venta desde Wallet**: Al vender una acción dentro de `WalletScreen` y regresar al Dashboard, el resumen de la pantalla principal no se recalculaba.
   - **Resumen de cartera no interactivo**: El widget superior *"Resumen de cartera"* en el Dashboard no permitía hacer tap para ir a la billetera.
   - **Drawer**: Al abrir *"Mi Billetera"* desde el menú lateral, no se cerraba el Drawer previamente ni se esperaba el retorno para refrescar los balances.
   - **Parsing frágil en WalletScreen**: `final int quantity = asset['quantity'];` fallaba si la API devolvía un número como punto flotante (`1.0`) o nulo, bloqueando el renderizado de la lista de portafolio.
   - **Ausencia de Pull-To-Refresh**: No existía `RefreshIndicator` en `WalletScreen` ni botón de actualización manual en el AppBar.

---

## 2. Archivos Modificados y Cambios Implementados

### Backend

#### A. [`backend/services/wallet.py`](backend/services/wallet.py)
- **Auto-sanación y consistencia en `get_wallet`**:
  - Sincroniza bidireccionalmente `sub_wallets.spot.portfolio` y `portfolio` en caso de inconsistencia.
  - Sincroniza `sub_wallets.spot.balance` y `balance` global automáticamente.
  - Asegura que `update_balance` llame a `get_wallet` para garantizar la existencia de la estructura antes de aplicar `$inc`.
- **Actualización atómica en `update_balance`**:
  - Un único `$inc` en MongoDB para actualizar ambos balances (`sub_wallets.{wallet_type}.balance` y `balance`) concurrentemente.
- **Normalización y limpieza en `add_transaction`**:
  - Conversión a mayúsculas del ticker (`ticker.upper()`) y enteros estrictos en cantidades.
  - Al vender, si `new_qty <= 0`, se elimina el ticker con `pop()` y se filtran activos con cantidad mayor a 0 antes de guardar.
- **Robustez en `buy_stock` y `sell_stock`**:
  - Fallback cruzado entre `sub_wallets.spot.portfolio` y `wallet.portfolio` para verificar existencias y evitar falsos errores de saldo insuficiente.

#### B. [`backend/api/wallet.py`](backend/api/wallet.py)
- En `/wallet/info`:
  - Soporte de fallback y sincronización de portafolio entre raíz y sub-billetera Spot.
  - Exclusión de cualquier posición con `quantity <= 0`.
  - Manejo seguro de `price` y `change`: verifica `is not None` antes de operar con porcentajes, previniendo caídas con HTTP 500.
  - Redondeo limpio a 2 decimales en todos los montos calculados.

---

### Frontend (Flutter)

#### C. [`frontend/lib/screens/wallet_screen.dart`](frontend/lib/screens/wallet_screen.dart)
- **Manejo seguro de tipos y nulos**:
  - Parseo con `(val as num?)?.toDouble() ?? 0.0` y `(val as num?)?.toInt() ?? 0`.
  - Filtro dinámico de activos con `quantity > 0`.
- **Parámetros URL correctos**:
  - `_sellStock` y `_depositFunds` ahora usan query parameters estructurados con `ApiConfig.buildUri`.
- **Interactividad y recarga**:
  - Incorporación de `RefreshIndicator` para pull-to-refresh.
  - Botón de actualización manual en el `AppBar`.
  - Tap en cualquier tarjeta del portafolio para abrir `StockDetailScreen` con auto-recarga al volver.

#### D. [`frontend/lib/screens/dashboard_screen.dart`](frontend/lib/screens/dashboard_screen.dart)
- **Acceso rápido**: La tarjeta superior *"Resumen de cartera"* ahora es clickeable (`GestureDetector`), navega a `WalletScreen` y refresca el balance al regresar.
- **Recarga tras compra/venta**: Tanto la navegación a `StockDetailScreen` como a `WalletScreen` esperan el retorno (`await Navigator.push`) y llaman a `_fetchDashboardWallet()`.
- **Drawer optimizado**: Se cierra el Drawer antes de abrir `WalletScreen`.
- **Pull-To-Refresh**: Agregado `RefreshIndicator` en el Dashboard para recargar todos los datos del mercado, portafolio y oportunidades simultáneamente.

---

## 3. Pruebas Creadas y Ejecutadas

Se crearon o modificaron los siguientes archivos de pruebas:

- [`backend/test/test_back/conftest.py`](backend/test/test_back/conftest.py) — Configuración global de pytest para `test_back/`: aplica parches de `mongomock` **antes** de importar cualquier módulo de la aplicación, evitando conexiones reales a MongoDB y permitiendo que la suite corra sin que la base de datos esté activa.
- [`backend/test/test_back/test_wallet_sync.py`](backend/test/test_back/test_wallet_sync.py) — Suite exhaustiva de tests de sincronización Wallet/Portafolio (22 casos de prueba).

### Casos de prueba en `test_wallet_sync.py`:

| # | Test | Qué verifica |
|---|------|--------------|
| 1 | `test_get_wallet_creation_and_auto_sync` | Creación inicial y estructura correcta de la billetera |
| 2 | `test_wallet_auto_sync_root_to_spot` | Sincronización automática root.portfolio → spot.portfolio |
| 3 | `test_wallet_auto_sync_spot_to_root` | Sincronización automática spot.portfolio → root.portfolio |
| 4 | `test_update_balance_deposit` | Depósito actualiza ambos balances de forma atómica |
| 5 | `test_update_balance_withdrawal` | Extracción reduce ambos balances correctamente |
| 6 | `test_update_balance_multiple_ops` | Múltiples operaciones acumulan correctamente |
| 7 | `test_buy_stock_basic` | Compra básica: descuento de saldo y registro en portafolio |
| 8 | `test_buy_stock_weighted_average_price` | Precio promedio ponderado en compras múltiples |
| 9 | `test_buy_stock_insufficient_balance` | Rechazo de compra con saldo insuficiente |
| 10 | `test_buy_stock_ticker_normalized_to_uppercase` | Normalización de ticker a mayúsculas |
| 11 | `test_sell_stock_partial` | Venta parcial: reduce cantidad, mantiene precio promedio |
| 12 | `test_sell_stock_full_removes_ticker` | Venta total: elimina ticker sin residuos con quantity=0 |
| 13 | `test_sell_stock_insufficient_quantity` | Rechazo de venta con cantidad mayor a la poseída |
| 14 | `test_sell_stock_unowned_ticker` | Rechazo de venta de ticker no poseído |
| 15 | `test_transfer_between_subwallets_valid` | Transferencia spot→earn correcta |
| 16 | `test_transfer_between_subwallets_insufficient` | Rechazo de transferencia por saldo insuficiente |
| 17 | `test_transfer_between_subwallets_negative_amount` | Rechazo de transferencia con monto negativo |
| 18 | `test_wallet_info_endpoint_pnl_calculation` | `/wallet/info` calcula balance, equity, pnl_abs, pnl_pct |
| 19 | `test_wallet_info_handles_none_change_without_crashing` | `change=None` no genera HTTP 500 |
| 20 | `test_wallet_info_excludes_zero_quantity_assets` | Activos con quantity=0 excluidos de portfolio_details |
| 21 | `test_wallet_deposit_valid_amount` | POST `/wallet/deposit` con monto válido |
| 22 | `test_wallet_deposit_negative_amount` | POST `/wallet/deposit` con monto negativo devuelve error |

### Resultado de la ejecución de tests (suite completa `test_back/`):
```bash
pytest test/test_back/ -v
======================= 39 passed, 7 warnings in 14.08s =======================
```

> **Nota técnica**: Los tests funcionan **sin MongoDB corriendo** gracias al `conftest.py` que inyecta `mongomock` a nivel de módulo antes de cualquier import, bloqueando conexiones a MongoDB real y al scheduler de modelos IA.
