from fastapi import APIRouter, Depends
from config.db import get_db
from services.wallet import get_wallet, update_balance
from services.stocks import get_stock_info
from api.auth import get_current_user

router = APIRouter()

@router.get("/wallet/info")
def wallet_info(current_user: dict = Depends(get_current_user)):
    wallet = get_wallet(current_user["email"])
    
    # Sincronización del portafolio entre raíz y sub_wallets.spot
    portfolio = wallet.get("portfolio", {})
    spot_portfolio = wallet.get("sub_wallets", {}).get("spot", {}).get("portfolio", {})
    if not portfolio and spot_portfolio:
        portfolio = spot_portfolio
    elif not spot_portfolio and portfolio:
        spot_portfolio = portfolio

    total_market_value = 0.0
    daily_pnl = 0.0
    previous_portfolio_value = 0.0
    detailed_portfolio = []

    for ticker, info in list(portfolio.items()):
        qty = int(info.get("quantity", 0))
        if qty <= 0:
            continue
        avg_price = float(info.get("average_price", 0.0))
        current_data = get_stock_info(ticker)
        
        current_price = avg_price
        daily_change_pct = 0.0
        if current_data:
            if current_data.get("price") is not None:
                current_price = float(current_data["price"])
            if current_data.get("change") is not None:
                daily_change_pct = float(current_data["change"])

        cost_basis = qty * avg_price
        market_value = qty * current_price
        previous_price = current_price / (1 + (daily_change_pct / 100)) if daily_change_pct > -100 else current_price
        pnl_abs = market_value - cost_basis
        pnl_pct = (pnl_abs / cost_basis * 100) if cost_basis > 0 else 0.0
        
        total_market_value += market_value
        previous_portfolio_value += qty * previous_price
        daily_pnl += market_value - (qty * previous_price)
        detailed_portfolio.append({
            "ticker": ticker.upper(), 
            "quantity": qty, 
            "average_price": round(avg_price, 2),
            "current_price": round(current_price, 2), 
            "pnl_abs": round(pnl_abs, 2), 
            "pnl_pct": round(pnl_pct, 2),
            "market_value": round(market_value, 2), 
            "daily_change_pct": round(daily_change_pct, 2)
        })

    balance = float(wallet.get("balance", 0.0))
    wallet["balance"] = round(balance, 2)
    wallet["portfolio_details"] = detailed_portfolio
    wallet["total_equity"] = round(balance + total_market_value, 2)
    previous_equity = balance + previous_portfolio_value
    wallet["daily_pnl"] = round(daily_pnl, 2)
    wallet["daily_pnl_pct"] = round((daily_pnl / previous_equity * 100) if previous_equity else 0.0, 2)
    if "_id" in wallet: del wallet["_id"]
    return {"status": "success", "wallet": wallet}

@router.post("/wallet/deposit")
def deposit_funds(amount: float, current_user: dict = Depends(get_current_user)):
    if amount <= 0: return {"status": "error", "message": "El monto debe ser positivo"}
    if update_balance(current_user["email"], amount):
        return {"status": "success", "message": f"Se han depositado ${amount} correctamente."}
    return {"status": "error", "message": "No se pudo actualizar el saldo."}

@router.get("/wallet/history")
def transaction_history(current_user: dict = Depends(get_current_user)):
    db = get_db()
    transactions = list(db.transactions.find({"email": current_user["email"]}).sort("timestamp", -1))
    for t in transactions:
        if "_id" in t: t["_id"] = str(t["_id"])
    return {"status": "success", "transactions": transactions}

@router.post("/wallet/transfer")
def transfer_funds_endpoint(from_wallet: str, to_wallet: str, amount: float, current_user: dict = Depends(get_current_user)):
    from services.wallet import transfer_between_subwallets
    success, message = transfer_between_subwallets(current_user["email"], from_wallet, to_wallet, amount)
    if success: return {"status": "success", "message": message}
    return {"status": "error", "message": message}
