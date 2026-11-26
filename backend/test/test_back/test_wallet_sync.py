"""
Tests de sincronización de Billetera (Wallet) y Portafolio.

Cubre:
  1. Creación inicial y auto-sanación de la billetera (sync portafolio raíz ↔ sub_wallets).
  2. Actualización atómica y sincronizada de balances (update_balance).
  3. Compra de acciones (buy_stock): descuento de saldo y cálculo de precio promedio.
  4. Venta parcial y total de acciones (sell_stock): limpieza de activos en 0.
  5. Rechazo de ventas inválidas (saldo insuficiente / ticker no poseído).
  6. Endpoint GET /wallet/info: cálculo de PnL y patrimonio.
  7. Manejo seguro de change=None sin crash HTTP 500.
  8. Endpoint POST /wallet/deposit: montos válidos e inválidos.

Nota: el parche de MongoDB se aplica en conftest.py antes de cualquier import.
"""

import pytest
from unittest.mock import patch


# ──────────────────────────────────────────────────────────────
# Imports de la aplicación (seguros gracias al parche en conftest)
# ──────────────────────────────────────────────────────────────
from services.wallet import (
    get_wallet,
    update_balance,
    buy_stock,
    sell_stock,
    transfer_between_subwallets,
)


# ══════════════════════════════════════════════════════════════
# 1. Creación inicial y auto-sanación
# ══════════════════════════════════════════════════════════════

def test_get_wallet_creation_and_auto_sync(mock_db, test_email):
    """Billetera nueva se crea con saldo inicial y estructura correcta."""
    wallet = get_wallet(test_email)

    assert wallet["email"] == test_email
    assert wallet["balance"] == 10000.0
    assert "sub_wallets" in wallet
    assert wallet["sub_wallets"]["spot"]["balance"] == 10000.0
    assert wallet["sub_wallets"]["earn"]["balance"] == 0.0
    assert isinstance(wallet["portfolio"], dict)


def test_wallet_auto_sync_root_to_spot(mock_db, test_email):
    """Si root.portfolio tiene datos y spot.portfolio está vacío → se sincronizan."""
    get_wallet(test_email)  # crear billetera

    # Simular inconsistencia: root tiene datos, spot está vacío
    mock_db.wallets.update_one(
        {"email": test_email},
        {
            "$set": {
                "portfolio": {"AAPL": {"quantity": 10, "average_price": 150.0}},
                "sub_wallets.spot.portfolio": {},
            }
        },
    )

    healed = get_wallet(test_email)
    assert "AAPL" in healed["sub_wallets"]["spot"]["portfolio"]
    assert healed["sub_wallets"]["spot"]["portfolio"]["AAPL"]["quantity"] == 10


def test_wallet_auto_sync_spot_to_root(mock_db, test_email):
    """Si spot.portfolio tiene datos y root.portfolio está vacío → se sincronizan."""
    get_wallet(test_email)

    mock_db.wallets.update_one(
        {"email": test_email},
        {
            "$set": {
                "portfolio": {},
                "sub_wallets.spot.portfolio": {"TSLA": {"quantity": 5, "average_price": 200.0}},
            }
        },
    )

    healed = get_wallet(test_email)
    assert "TSLA" in healed["portfolio"]
    assert healed["portfolio"]["TSLA"]["quantity"] == 5


# ══════════════════════════════════════════════════════════════
# 2. update_balance — actualización atómica
# ══════════════════════════════════════════════════════════════

def test_update_balance_deposit(mock_db, test_email):
    """Depósito actualiza ambos balances (root y spot) de forma atómica."""
    get_wallet(test_email)

    result = update_balance(test_email, 500.0, "spot")
    assert result is True

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 10500.0
    assert wallet["sub_wallets"]["spot"]["balance"] == 10500.0


def test_update_balance_withdrawal(mock_db, test_email):
    """Extracción reduce ambos balances correctamente."""
    get_wallet(test_email)
    update_balance(test_email, -200.0, "spot")

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 9800.0
    assert wallet["sub_wallets"]["spot"]["balance"] == 9800.0


def test_update_balance_multiple_ops(mock_db, test_email):
    """Múltiples depósitos y extracciones acumulan correctamente."""
    get_wallet(test_email)
    update_balance(test_email, 500.0, "spot")   # 10500
    update_balance(test_email, -200.0, "spot")  # 10300
    update_balance(test_email, 100.0, "spot")   # 10400

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 10400.0
    assert wallet["sub_wallets"]["spot"]["balance"] == 10400.0


# ══════════════════════════════════════════════════════════════
# 3. buy_stock — compra y precio promedio ponderado
# ══════════════════════════════════════════════════════════════

def test_buy_stock_basic(mock_db, test_email):
    """Compra básica: descuenta saldo y registra en portafolio."""
    get_wallet(test_email)

    success, msg = buy_stock(test_email, "AAPL", 2, 150.0)
    assert success is True
    assert "exitosa" in msg.lower()

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 9700.0
    assert wallet["sub_wallets"]["spot"]["balance"] == 9700.0
    assert wallet["portfolio"]["AAPL"]["quantity"] == 2
    assert wallet["portfolio"]["AAPL"]["average_price"] == 150.0
    assert wallet["sub_wallets"]["spot"]["portfolio"]["AAPL"]["quantity"] == 2


def test_buy_stock_weighted_average_price(mock_db, test_email):
    """Precio promedio ponderado correcto en compras múltiples del mismo ticker."""
    get_wallet(test_email)
    buy_stock(test_email, "AAPL", 2, 150.0)   # 2 acciones @ 150
    buy_stock(test_email, "aapl", 1, 180.0)   # 1 acción  @ 180

    # Precio promedio esperado: (2*150 + 1*180) / 3 = 160.0
    wallet = get_wallet(test_email)
    assert wallet["balance"] == 9520.0  # 10000 - 300 - 180
    assert wallet["portfolio"]["AAPL"]["quantity"] == 3
    assert wallet["portfolio"]["AAPL"]["average_price"] == 160.0
    assert wallet["sub_wallets"]["spot"]["portfolio"]["AAPL"]["quantity"] == 3


def test_buy_stock_insufficient_balance(mock_db, test_email):
    """Compra rechazada cuando saldo es insuficiente."""
    get_wallet(test_email)

    success, msg = buy_stock(test_email, "AAPL", 100, 200.0)  # 20000 > 10000
    assert success is False
    assert "insuficiente" in msg.lower()


def test_buy_stock_ticker_normalized_to_uppercase(mock_db, test_email):
    """El ticker se normaliza a mayúsculas aunque se ingrese en minúsculas."""
    get_wallet(test_email)
    buy_stock(test_email, "msft", 3, 100.0)

    wallet = get_wallet(test_email)
    assert "MSFT" in wallet["portfolio"]
    assert "msft" not in wallet["portfolio"]


# ══════════════════════════════════════════════════════════════
# 4. sell_stock — venta parcial y total
# ══════════════════════════════════════════════════════════════

def test_sell_stock_partial(mock_db, test_email):
    """Venta parcial reduce cantidad y mantiene precio promedio."""
    get_wallet(test_email)
    buy_stock(test_email, "MSFT", 5, 200.0)  # saldo: 9000

    success, msg = sell_stock(test_email, "MSFT", 2, 220.0)  # +440 → saldo: 9440
    assert success is True
    assert "exitosa" in msg.lower()

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 9440.0
    assert wallet["portfolio"]["MSFT"]["quantity"] == 3
    assert wallet["portfolio"]["MSFT"]["average_price"] == 200.0


def test_sell_stock_full_removes_ticker(mock_db, test_email):
    """Venta total elimina el ticker del portafolio (sin dejar residuos en 0)."""
    get_wallet(test_email)
    buy_stock(test_email, "MSFT", 5, 200.0)   # saldo: 9000

    # Vender 2 primero (parcial)
    sell_stock(test_email, "MSFT", 2, 220.0)  # saldo: 9440
    # Luego vender las 3 restantes
    success, _ = sell_stock(test_email, "msft", 3, 250.0)  # saldo: 10190
    assert success is True

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 10190.0
    assert "MSFT" not in wallet["portfolio"]
    assert "MSFT" not in wallet["sub_wallets"]["spot"]["portfolio"]


def test_sell_stock_insufficient_quantity(mock_db, test_email):
    """No se pueden vender más acciones de las que se poseen."""
    get_wallet(test_email)
    buy_stock(test_email, "NVDA", 2, 100.0)

    success, msg = sell_stock(test_email, "NVDA", 5, 120.0)
    assert success is False
    assert "No tienes suficientes acciones" in msg


def test_sell_stock_unowned_ticker(mock_db, test_email):
    """No se puede vender un ticker que no está en el portafolio."""
    get_wallet(test_email)

    success, msg = sell_stock(test_email, "TSLA", 1, 200.0)
    assert success is False
    assert "No tienes suficientes acciones" in msg


# ══════════════════════════════════════════════════════════════
# 5. transfer_between_subwallets
# ══════════════════════════════════════════════════════════════

def test_transfer_between_subwallets_valid(mock_db, test_email):
    """Transferencia válida de spot → earn deduce y acredita correctamente."""
    get_wallet(test_email)

    success, msg = transfer_between_subwallets(test_email, "spot", "earn", 500.0)
    assert success is True
    assert "exitosa" in msg.lower()

    wallet = get_wallet(test_email)
    assert wallet["sub_wallets"]["spot"]["balance"] == 9500.0
    assert wallet["sub_wallets"]["earn"]["balance"] == 500.0


def test_transfer_between_subwallets_insufficient(mock_db, test_email):
    """Transferencia rechazada si saldo insuficiente en sub-billetera origen."""
    get_wallet(test_email)

    success, msg = transfer_between_subwallets(test_email, "earn", "spot", 500.0)
    assert success is False
    assert "insuficiente" in msg.lower()


def test_transfer_between_subwallets_negative_amount(mock_db, test_email):
    """Transferencia rechazada si el monto es negativo o cero."""
    get_wallet(test_email)

    success, msg = transfer_between_subwallets(test_email, "spot", "earn", -100.0)
    assert success is False


# ══════════════════════════════════════════════════════════════
# 6 & 7. Endpoint GET /wallet/info — PnL y manejo de None
# ══════════════════════════════════════════════════════════════

@patch("api.wallet.get_stock_info")
def test_wallet_info_endpoint_pnl_calculation(mock_stock_info, mock_db, test_email, auth_headers):
    """
    El endpoint /wallet/info calcula correctamente:
    - balance, total_equity, pnl_abs, pnl_pct por posición.
    """
    from fastapi.testclient import TestClient
    from main import app

    mock_db.users.insert_one({"email": test_email, "name": "Investor"})
    get_wallet(test_email)
    buy_stock(test_email, "AAPL", 2, 150.0)  # 2 acciones @ 150 → saldo 9700

    mock_stock_info.return_value = {
        "price": 160.0,
        "change": 5.0,
        "volume": 1_000_000,
    }

    test_client = TestClient(app)
    res = test_client.get("/wallet/info", headers=auth_headers)
    assert res.status_code == 200

    data = res.json()
    assert data["status"] == "success"
    w = data["wallet"]

    assert w["balance"] == 9700.0
    assert len(w["portfolio_details"]) == 1

    item = w["portfolio_details"][0]
    assert item["ticker"] == "AAPL"
    assert item["quantity"] == 2
    assert item["average_price"] == 150.0
    assert item["current_price"] == 160.0
    assert item["pnl_abs"] == 20.0        # 2 * (160 - 150)
    assert item["pnl_pct"] == 6.67        # 20 / 300 * 100

    # total_equity = balance + market_value = 9700 + 320 = 10020
    assert w["total_equity"] == 10020.0


@patch("api.wallet.get_stock_info")
def test_wallet_info_handles_none_change_without_crashing(mock_stock_info, mock_db, test_email, auth_headers):
    """
    Cuando get_stock_info devuelve change=None el endpoint NO debe lanzar
    un TypeError (HTTP 500). Debe responder 200 con datos parciales.
    """
    from fastapi.testclient import TestClient
    from main import app

    mock_db.users.insert_one({"email": test_email, "name": "Investor"})
    get_wallet(test_email)
    buy_stock(test_email, "GOOGL", 1, 100.0)

    mock_stock_info.return_value = {
        "price": 110.0,
        "change": None,
        "volume": 500_000,
    }

    test_client = TestClient(app)
    res = test_client.get("/wallet/info", headers=auth_headers)
    assert res.status_code == 200

    data = res.json()
    assert data["status"] == "success"
    assert data["wallet"]["portfolio_details"][0]["ticker"] == "GOOGL"


@patch("api.wallet.get_stock_info")
def test_wallet_info_excludes_zero_quantity_assets(mock_stock_info, mock_db, test_email, auth_headers):
    """
    Activos con quantity=0 no deben aparecer en portfolio_details.
    """
    from fastapi.testclient import TestClient
    from main import app

    mock_db.users.insert_one({"email": test_email, "name": "Investor"})
    get_wallet(test_email)
    buy_stock(test_email, "AAPL", 2, 100.0)
    sell_stock(test_email, "AAPL", 2, 110.0)  # venta total → 0 unidades

    mock_stock_info.return_value = {"price": 110.0, "change": 0.0, "volume": 100_000}

    test_client = TestClient(app)
    res = test_client.get("/wallet/info", headers=auth_headers)
    assert res.status_code == 200

    details = res.json()["wallet"]["portfolio_details"]
    assert all(item["ticker"] != "AAPL" for item in details)


# ══════════════════════════════════════════════════════════════
# 8. Endpoint POST /wallet/deposit
# ══════════════════════════════════════════════════════════════

def test_wallet_deposit_valid_amount(mock_db, test_email, auth_headers):
    """Depósito válido actualiza balance en DB y devuelve status=success."""
    from fastapi.testclient import TestClient
    from main import app

    mock_db.users.insert_one({"email": test_email, "name": "Investor"})
    get_wallet(test_email)

    test_client = TestClient(app)
    res = test_client.post("/wallet/deposit?amount=500", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["status"] == "success"

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 10500.0
    assert wallet["sub_wallets"]["spot"]["balance"] == 10500.0


def test_wallet_deposit_negative_amount(mock_db, test_email, auth_headers):
    """Depósito negativo devuelve status=error sin modificar el saldo."""
    from fastapi.testclient import TestClient
    from main import app

    mock_db.users.insert_one({"email": test_email, "name": "Investor"})
    get_wallet(test_email)

    test_client = TestClient(app)
    res = test_client.post("/wallet/deposit?amount=-100", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["status"] == "error"

    wallet = get_wallet(test_email)
    assert wallet["balance"] == 10000.0  # sin cambios
