from config.db import get_db
from datetime import datetime, timezone

def get_wallet(email: str):
    db = get_db()
    wallet = db.wallets.find_one({"email": email})
    if not wallet:
        # Crear billetera inicial con 10,000 USD virtuales para pruebas
        wallet = {
            "email": email,
            "balance": 10000.0,
            "sub_wallets": {
                "spot": {"balance": 10000.0, "portfolio": {}},
                "earn": {"balance": 0.0, "portfolio": {}}
            },
            "portfolio": {}, # {ticker: {"quantity": int, "average_price": float}}
            "last_update": datetime.now(timezone.utc)
        }
        db.wallets.insert_one(wallet)
    else:
        # Migración y sincronización de consistencia
        needs_update = False
        update_set = {}
        
        if "sub_wallets" not in wallet:
            balance = float(wallet.get("balance", 10000.0))
            portfolio = wallet.get("portfolio", {})
            sub_wallets = {
                "spot": {"balance": balance, "portfolio": portfolio},
                "earn": {"balance": 0.0, "portfolio": {}}
            }
            wallet["sub_wallets"] = sub_wallets
            update_set["sub_wallets"] = sub_wallets
            needs_update = True
        else:
            spot = wallet["sub_wallets"].setdefault("spot", {})
            wallet["sub_wallets"].setdefault("earn", {"balance": 0.0, "portfolio": {}})
            
            # Sincronizar balances si difieren o falta alguno
            spot_balance = spot.get("balance")
            root_balance = wallet.get("balance")
            if spot_balance is None and root_balance is not None:
                spot["balance"] = float(root_balance)
                update_set["sub_wallets.spot.balance"] = spot["balance"]
                needs_update = True
            elif root_balance is None and spot_balance is not None:
                wallet["balance"] = float(spot_balance)
                update_set["balance"] = wallet["balance"]
                needs_update = True
                
            # Sincronizar portafolios entre sub_wallets.spot y root portfolio
            spot_p = spot.get("portfolio", {})
            root_p = wallet.get("portfolio", {})
            if not spot_p and root_p:
                spot["portfolio"] = root_p
                update_set["sub_wallets.spot.portfolio"] = root_p
                needs_update = True
            elif not root_p and spot_p:
                wallet["portfolio"] = spot_p
                update_set["portfolio"] = spot_p
                needs_update = True

        if needs_update:
            update_set["last_update"] = datetime.now(timezone.utc)
            db.wallets.update_one({"email": email}, {"$set": update_set})

    return wallet

def transfer_between_subwallets(email: str, from_wallet: str, to_wallet: str, amount: float):
    if amount <= 0:
        return False, "El monto debe ser positivo"
    
    db = get_db()
    wallet = get_wallet(email)
    
    if from_wallet not in wallet["sub_wallets"] or to_wallet not in wallet["sub_wallets"]:
        return False, "Sub-billetera no válida"
        
    if wallet["sub_wallets"][from_wallet]["balance"] < amount:
        return False, f"Saldo insuficiente en {from_wallet}"
        
    inc_ops = {
        f"sub_wallets.{from_wallet}.balance": -amount,
        f"sub_wallets.{to_wallet}.balance": amount,
    }
    if from_wallet == "spot":
        inc_ops["balance"] = -amount
    elif to_wallet == "spot":
        inc_ops["balance"] = amount

    db.wallets.update_one(
        {"email": email},
        {
            "$inc": inc_ops,
            "$set": {"last_update": datetime.now(timezone.utc)}
        }
    )
    return True, f"Transferencia de ${amount} desde {from_wallet} a {to_wallet} exitosa"

def update_balance(email: str, amount: float, wallet_type: str = "spot"):
    db = get_db()
    # Asegurar que la billetera exista y esté sincronizada antes de modificar balance
    get_wallet(email)
    result = db.wallets.update_one(
        {"email": email},
        {
            "$inc": {
                f"sub_wallets.{wallet_type}.balance": amount,
                "balance": amount
            },
            "$set": {"last_update": datetime.now(timezone.utc)}
        }
    )
    return result.modified_count > 0

def add_transaction(email: str, ticker: str, quantity: int, price: float, side: str, wallet_type: str = "spot"):
    """
    side: 'buy' o 'sell'
    """
    db = get_db()
    ticker_up = ticker.upper()
    quantity = int(quantity)
    price = float(price)
    
    transaction = {
        "email": email,
        "ticker": ticker_up,
        "quantity": quantity,
        "price": price,
        "side": side,
        "total": quantity * price,
        "wallet_type": wallet_type,
        "timestamp": datetime.now(timezone.utc)
    }
    db.transactions.insert_one(transaction)
    
    # Actualizar portafolio de la sub-billetera y global
    wallet = get_wallet(email)
    sub_wallet = wallet.get("sub_wallets", {}).get(wallet_type, {})
    portfolio = dict(sub_wallet.get("portfolio") or wallet.get("portfolio") or {})
    
    asset_info = portfolio.get(ticker_up, {"quantity": 0, "average_price": 0.0})
    current_qty = int(asset_info.get("quantity", 0))
    current_avg = float(asset_info.get("average_price", 0.0))

    if side == "buy":
        new_qty = current_qty + quantity
        new_avg = ((current_qty * current_avg) + (quantity * price)) / new_qty
        portfolio[ticker_up] = {"quantity": new_qty, "average_price": new_avg}
    else:
        new_qty = current_qty - quantity
        if new_qty <= 0:
            portfolio.pop(ticker_up, None)
        else:
            portfolio[ticker_up] = {"quantity": new_qty, "average_price": current_avg}

    # Limpiar cualquier residuo con quantity <= 0
    clean_portfolio = {k: v for k, v in portfolio.items() if int(v.get("quantity", 0)) > 0}
        
    db.wallets.update_one(
        {"email": email},
        {
            "$set": {
                f"sub_wallets.{wallet_type}.portfolio": clean_portfolio,
                "portfolio": clean_portfolio,
                "last_update": datetime.now(timezone.utc)
            }
        }
    )

def buy_stock(email: str, ticker: str, quantity: int, price: float, wallet_type: str = "spot"):
    ticker_up = ticker.upper()
    quantity = int(quantity)
    price = float(price)
    wallet = get_wallet(email)
    total_cost = quantity * price
    
    sub_wallet_balance = wallet.get("sub_wallets", {}).get(wallet_type, {}).get("balance", wallet.get("balance", 0.0))
    
    if sub_wallet_balance < total_cost:
        return False, f"Saldo insuficiente en {wallet_type} para completar la compra."
    
    # Restar saldo atómicamente
    update_balance(email, -total_cost, wallet_type)
    # Registrar transacción y actualizar portafolio
    add_transaction(email, ticker_up, quantity, price, "buy", wallet_type)
    
    return True, f"Compra de {quantity} acciones de {ticker_up} exitosa en {wallet_type}."

def sell_stock(email: str, ticker: str, quantity: int, price: float, wallet_type: str = "spot"):
    ticker_up = ticker.upper()
    quantity = int(quantity)
    price = float(price)
    wallet = get_wallet(email)
    sub_wallet = wallet.get("sub_wallets", {}).get(wallet_type, {})
    portfolio = dict(sub_wallet.get("portfolio") or wallet.get("portfolio") or {})
    
    asset_info = portfolio.get(ticker_up, {"quantity": 0})
    current_qty = int(asset_info.get("quantity", 0))
    if current_qty < quantity:
        return False, f"No tienes suficientes acciones de {ticker_up} en {wallet_type} para vender (tienes {current_qty})."
    
    # Sumar saldo atómicamente
    total_gain = quantity * price
    update_balance(email, total_gain, wallet_type)
    # Registrar transacción y actualizar portafolio
    add_transaction(email, ticker_up, quantity, price, "sell", wallet_type)
    
    return True, f"Venta de {quantity} acciones de {ticker_up} exitosa en {wallet_type}."
