"""
╔══════════════════════════════════════════════════════════════════════════════╗
║          SUITE COMPLETA DE TESTS — Acciones Inteligentes Backend            ║
╠══════════════════════════════════════════════════════════════════════════════╣
║  Secciones:                                                                 ║
║   A. API & Endpoints (Auth, Watchlist, Trading, Wallet)                     ║
║   B. ML Preprocessing (indicadores técnicos básicos)                        ║
║   C. ML Fase 1 — Backtesting, Métricas Financieras, TimeSeriesValidator     ║
║   D. ML Fase 2 — DataLoader extensible, Feature Engineering avanzado        ║
║   E. ML Fase 3 — Logging estructurado (JSONFormatter), Pipeline diario      ║
║   F. Wallet Sync — Creación, balances, compra/venta, endpoints              ║
║                                                                             ║
║  Los tests corren SIN MongoDB activo gracias al parche global de            ║
║  conftest.py (mongomock + scheduler mock).                                  ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

import json
import logging
import os
import pytest
import numpy as np
import pandas as pd
from unittest.mock import patch, MagicMock


# ─────────────────────────────────────────────────────────────────────────────
# SECCIÓN A — API & Endpoints
# ─────────────────────────────────────────────────────────────────────────────

class TestAPIEndpoints:
    """Tests de endpoints FastAPI usando TestClient + mocks (sin server real)."""

    # ── Watchlist ─────────────────────────────────────────────────────────────

    def test_add_to_watchlist(self, mock_db, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        client = TestClient(app)

        mock_db.users.insert_one({"email": "investor@test.com", "watchlist": []})
        response = client.post("/user/watchlist/AAPL", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["status"] == "success"

    def test_remove_from_watchlist(self, mock_db, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        client = TestClient(app)

        mock_db.users.insert_one({"email": "investor@test.com", "watchlist": []})
        response = client.delete("/user/watchlist/AAPL", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["status"] == "success"

    # ── Trading ───────────────────────────────────────────────────────────────

    @patch("api.trading.get_stock_info")
    @patch("api.trading.sell_stock")
    def test_sell_endpoint_success(self, mock_sell, mock_info, mock_db, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        client = TestClient(app)

        mock_db.users.insert_one({"email": "investor@test.com", "watchlist": []})
        mock_info.return_value = {"price": 150.0}
        mock_sell.return_value = (True, "Venta exitosa")

        res = client.post("/trade/sell?ticker=AAPL&quantity=2", headers=auth_headers)
        assert res.status_code == 200
        assert res.json() == {"status": "success", "message": "Venta exitosa", "price_sold": 150.0}
        assert mock_sell.called

    @patch("api.trading.get_stock_info")
    @patch("api.trading.sell_stock")
    def test_sell_endpoint_insufficient(self, mock_sell, mock_info, mock_db, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        client = TestClient(app)

        mock_db.users.insert_one({"email": "investor@test.com", "watchlist": []})
        mock_info.return_value = {"price": 150.0}
        mock_sell.return_value = (False, "No posees suficientes acciones")

        res = client.post("/trade/sell?ticker=AAPL&quantity=10", headers=auth_headers)
        assert res.status_code == 200
        assert res.json() == {"status": "error", "message": "No posees suficientes acciones"}

    # ── WebSocket ─────────────────────────────────────────────────────────────

    def test_websocket_market_connects(self):
        from fastapi.testclient import TestClient
        from main import app
        client = TestClient(app)

        with client.websocket_connect("/ws/market") as ws:
            ws.send_text("ping")
            assert True  # sin crash = conexión OK


# ─────────────────────────────────────────────────────────────────────────────
# SECCIÓN B — ML Preprocessing
# ─────────────────────────────────────────────────────────────────────────────

def _preprocess_financial_data(data: pd.DataFrame) -> pd.DataFrame:
    """
    Simula el pipeline de preprocesamiento para XGBoost:
    añade SMA_20 y Daily_Return, elimina NaNs.
    """
    df = data.copy()
    if df.empty:
        return df
    df["SMA_20"] = df["Close"].rolling(window=20).mean()
    df["Daily_Return"] = df["Close"].pct_change()
    return df.dropna()


@pytest.fixture
def mock_stock_data_30d():
    """30 días de datos OHLCV sintéticos."""
    dates = pd.date_range(start="2023-01-01", periods=30)
    return pd.DataFrame(
        {
            "Open":   np.random.uniform(100, 150, 30),
            "High":   np.random.uniform(150, 160, 30),
            "Low":    np.random.uniform(90, 100, 30),
            "Close":  np.random.uniform(105, 145, 30),
            "Volume": np.random.randint(1000, 10000, 30),
        },
        index=dates,
    )


class TestMLPreprocessing:
    """Pruebas del pipeline básico de preprocesamiento de datos financieros."""

    def test_adds_expected_features(self, mock_stock_data_30d):
        processed = _preprocess_financial_data(mock_stock_data_30d)
        for col in ["SMA_20", "Daily_Return"]:
            assert col in processed.columns, f"Falta columna: {col}"

    def test_handles_nans(self, mock_stock_data_30d):
        processed = _preprocess_financial_data(mock_stock_data_30d)
        assert not processed.isnull().values.any(), "Contiene NaN tras preprocesamiento"

    def test_output_dimensions(self):
        """Con ventana=20 y 25 filas → quedan 25-19=6 filas."""
        dates = pd.date_range(start="2023-01-01", periods=25)
        df = pd.DataFrame({"Close": np.linspace(100, 124, 25)}, index=dates)
        processed = _preprocess_financial_data(df)
        assert len(processed) == 6, f"Esperaba 6 filas, obtuvo {len(processed)}"


# ─────────────────────────────────────────────────────────────────────────────
# SECCIÓN C — ML Fase 1: Backtesting, Métricas Financieras, TimeSeriesValidator
# ─────────────────────────────────────────────────────────────────────────────

class TestMLPhase1Backtesting:
    """
    Fase 1: Cálculo de métricas financieras (Sharpe, Sortino, Drawdown, Win Rate),
    motor de backtest y validación temporal sin data-leakage.
    """

    def test_calculate_financial_metrics(self):
        from ml.backtesting.metrics import calculate_financial_metrics

        dates = pd.date_range("2024-01-01", periods=100, freq="B")
        equity = np.linspace(10000, 12000, 100)
        equity[50:60] -= 500  # drawdown temporal
        equity_series = pd.Series(equity, index=dates)

        trades = pd.DataFrame([
            {"pnl": 200.0, "return_pct": 2.0},
            {"pnl": -100.0, "return_pct": -1.0},
            {"pnl": 300.0, "return_pct": 3.0},
        ])

        metrics = calculate_financial_metrics(equity_series, trades_df=trades)

        for key in ("total_return_pct", "sharpe_ratio", "sortino_ratio",
                    "max_drawdown_pct", "win_rate_pct", "profit_factor"):
            assert key in metrics, f"Métrica faltante: {key}"

        assert metrics["total_trades"] == 3
        assert metrics["win_rate_pct"] == pytest.approx(66.67, 0.1)
        assert metrics["profit_factor"] == pytest.approx(5.0, 0.1)
        assert metrics["max_drawdown_pct"] <= 0.0

    def test_backtest_simulator_execution(self):
        from ml.backtesting.engine import BacktestSimulator, BacktestConfig

        dates = pd.date_range("2024-01-01", periods=10, freq="B")
        prices  = [100, 102, 105, 103, 101, 104, 108, 107, 106, 110]
        signals = [0, 1, 1, 1, 0, 1, 1, 1, 0, 0]

        df = pd.DataFrame({"Close": prices}, index=dates)
        config = BacktestConfig(
            initial_capital=10_000.0,
            commission_pct=0.001,
            slippage_pct=0.0005,
        )
        results = BacktestSimulator(config).run(df, signals, price_col="Close")

        assert "metrics" in results
        assert "benchmark_metrics" in results
        assert "equity_curve" in results
        assert len(results["equity_curve"]) == 10
        assert len(results["trades"]) >= 1

    def test_timeseries_validator_no_data_leakage(self):
        from ml.validation.walk_forward import TimeSeriesValidator

        X = pd.DataFrame(np.random.randn(100, 4), columns=["f1", "f2", "f3", "f4"])
        y = pd.Series(np.random.randint(0, 2, size=100))

        splits = list(TimeSeriesValidator(n_splits=3).split(X, y))
        assert len(splits) == 3
        for train_idx, val_idx in splits:
            assert max(train_idx) < min(val_idx), "Data leakage detectado en split temporal"

    @patch("yfinance.Ticker")
    def test_train_and_backtest_pipeline_mocked(self, mock_ticker):
        from ml.trainer import train_and_backtest_pipeline

        dates = pd.date_range("2023-01-01", periods=150, freq="B")
        mock_df = pd.DataFrame(
            {
                "Open":   np.linspace(100, 150, 150) + np.random.randn(150),
                "High":   np.linspace(102, 152, 150) + np.random.randn(150),
                "Low":    np.linspace(98, 148, 150) + np.random.randn(150),
                "Close":  np.linspace(100, 150, 150) + np.random.randn(150),
                "Volume": np.random.randint(10000, 50000, size=150),
            },
            index=dates,
        )
        mock_stock = MagicMock()
        mock_stock.history.return_value = mock_df
        mock_ticker.return_value = mock_stock

        model, report = train_and_backtest_pipeline(ticker="AAPL", period="1y", n_splits=3)

        assert model is not None
        assert hasattr(model, "optimal_threshold")
        assert "ml_validation_metrics" in report
        assert "financial_metrics" in report
        assert "sharpe_ratio" in report["financial_metrics"]
        assert "max_drawdown_pct" in report["financial_metrics"]


# ─────────────────────────────────────────────────────────────────────────────
# SECCIÓN D — ML Fase 2: DataLoader extensible, Feature Engineering avanzado
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_ohlcv_df():
    """DataFrame OHLCV sintético y consistente de 100 periodos."""
    dates = pd.date_range("2024-01-01", periods=100, freq="B")
    np.random.seed(42)
    close  = 100.0 + np.cumsum(np.random.randn(100) * 1.5)
    high   = close + np.random.uniform(0.5, 2.0, 100)
    low    = close - np.random.uniform(0.5, 2.0, 100)
    open_p = low + np.random.uniform(0.0, high - low, 100)
    volume = np.random.randint(10000, 100000, 100)
    return pd.DataFrame(
        {"Open": open_p, "High": high, "Low": low, "Close": close, "Volume": volume},
        index=dates,
    )


class TestMLPhase2FeaturesAndDataLoader:
    """
    Fase 2: DataLoader factory, MemoryDataLoader, y cálculo de indicadores
    técnicos avanzados (Bollinger, ATR, VWAP, RSI, MACD, EMAs).
    """

    def test_data_loader_factory_and_memory_loader(self, sample_ohlcv_df):
        from ml.data import DataLoader, MemoryDataLoader, YFinanceDataLoader, get_data_loader

        loader = MemoryDataLoader({"TEST": sample_ohlcv_df})
        df = loader.fetch_data("TEST")

        assert not df.empty
        assert len(df) == 100
        assert all(col in df.columns for col in DataLoader.REQUIRED_COLUMNS)

        with pytest.raises(ValueError, match="no encontrado"):
            loader.fetch_data("NON_EXISTENT")

        assert isinstance(get_data_loader("memory", data_map={"TEST": sample_ohlcv_df}), MemoryDataLoader)
        assert isinstance(get_data_loader("yfinance"), YFinanceDataLoader)

    def test_advanced_technical_indicators(self, sample_ohlcv_df):
        from ml.features import add_technical_indicators

        df = add_technical_indicators(sample_ohlcv_df)

        # Bollinger Bands
        for col in ("BB_High_Dist", "BB_Low_Dist", "BB_Width", "BB_Pct"):
            assert col in df.columns, f"Columna faltante: {col}"

        # ATR
        assert "ATR" in df.columns and "ATR_Pct" in df.columns
        assert (df["ATR"].iloc[14:] > 0).all()

        # VWAP
        assert "VWAP" in df.columns and "VWAP_Dist" in df.columns

        # Volatilidad histórica
        for col in ("Volatility", "Volatility_20d", "Hist_Vol_Ann"):
            assert col in df.columns
        assert (df["Hist_Vol_Ann"].dropna() >= 0).all()

        # Momentum y tendencia
        for col in ("RSI", "MACD", "EMA5", "EMA20", "EMA50"):
            assert col in df.columns

    def test_pipeline_with_custom_dataloader(self, sample_ohlcv_df):
        from ml.data import MemoryDataLoader
        from ml.trainer import train_and_backtest_pipeline

        loader = MemoryDataLoader({"SYNTH": sample_ohlcv_df})
        model, report = train_and_backtest_pipeline(ticker="SYNTH", n_splits=3, data_loader=loader)

        assert model is not None
        assert "ml_validation_metrics" in report
        assert "financial_metrics" in report
        assert report["financial_metrics"]["total_return_pct"] is not None


# ─────────────────────────────────────────────────────────────────────────────
# SECCIÓN E — ML Fase 3: Logging estructurado y Pipeline diario MLOps
# ─────────────────────────────────────────────────────────────────────────────

class TestMLPhase3MLOpsAndPipeline:
    """
    Fase 3: JSONFormatter genera logs parseables; pipeline diario
    orquesta entrenamiento y escribe JSON de métricas.
    """

    def test_json_formatter_structure(self):
        from core.logger import JSONFormatter

        formatter = JSONFormatter()
        record = logging.LogRecord(
            name="test_logger", level=logging.INFO,
            pathname="test_file.py", lineno=42,
            msg="Operación completada con éxito",
            args=(), exc_info=None,
        )
        record.extra_data = {"ticker": "AAPL", "sharpe": 1.85}

        log_json = json.loads(formatter.format(record))

        assert log_json["level"] == "INFO"
        assert log_json["logger"] == "test_logger"
        assert log_json["message"] == "Operación completada con éxito"
        assert log_json["lineNo"] == 42
        assert "timestamp" in log_json
        assert log_json["data"]["ticker"] == "AAPL"
        assert log_json["data"]["sharpe"] == 1.85

    @patch("scripts.daily_ml_pipeline.train_and_backtest_pipeline")
    @patch("scripts.daily_ml_pipeline.get_data_loader")
    def test_run_daily_pipeline_execution(self, mock_get_loader, mock_train_pipeline, tmp_path):
        from scripts.daily_ml_pipeline import run_daily_pipeline

        mock_get_loader.return_value = MagicMock()
        mock_report = {
            "ticker": "AAPL", "period": "2y", "optimal_threshold": 0.52,
            "ml_validation_metrics": {"mean_accuracy": 0.62, "std_accuracy": 0.04, "mean_auc": 0.68},
            "financial_metrics": {
                "total_return_pct": 24.5, "sharpe_ratio": 1.42,
                "max_drawdown_pct": -8.3, "win_rate_pct": 58.0,
                "profit_factor": 2.1, "total_trades": 12,
            },
            "benchmark_metrics": {"total_return_pct": 15.0, "max_drawdown_pct": -14.2},
            "total_trades_executed": 12,
        }
        mock_train_pipeline.return_value = (MagicMock(), mock_report)

        output_dir = str(tmp_path / "test_reports")
        result = run_daily_pipeline(
            tickers=["AAPL", "MSFT"], period="2y",
            output_dir=output_dir, save_to_mongo=False,
        )

        assert "AAPL" in result["processed_tickers"]
        assert "MSFT" in result["processed_tickers"]
        assert len(result["failed_tickers"]) == 0

        files = os.listdir(output_dir)
        assert len(files) == 1
        assert files[0].startswith("daily_metrics_") and files[0].endswith(".json")

        with open(os.path.join(output_dir, files[0]), encoding="utf-8") as f:
            data = json.load(f)
        assert "AAPL" in data["summary"]
        assert data["summary"]["AAPL"]["financial_metrics"]["sharpe_ratio"] == 1.42


# ─────────────────────────────────────────────────────────────────────────────
# SECCIÓN F — Wallet Sync: Creación, balances, compra/venta, endpoints
# ─────────────────────────────────────────────────────────────────────────────

class TestWalletCreationAndSync:
    """Creación inicial y auto-sanación (sincronización) del portafolio."""

    def test_wallet_created_with_initial_balance(self, mock_db, test_email):
        from services.wallet import get_wallet
        wallet = get_wallet(test_email)

        assert wallet["email"] == test_email
        assert wallet["balance"] == 10000.0
        assert wallet["sub_wallets"]["spot"]["balance"] == 10000.0
        assert wallet["sub_wallets"]["earn"]["balance"] == 0.0

    def test_auto_sync_root_portfolio_to_spot(self, mock_db, test_email):
        from services.wallet import get_wallet
        get_wallet(test_email)

        mock_db.wallets.update_one(
            {"email": test_email},
            {"$set": {
                "portfolio": {"AAPL": {"quantity": 10, "average_price": 150.0}},
                "sub_wallets.spot.portfolio": {},
            }},
        )

        healed = get_wallet(test_email)
        assert "AAPL" in healed["sub_wallets"]["spot"]["portfolio"]
        assert healed["sub_wallets"]["spot"]["portfolio"]["AAPL"]["quantity"] == 10

    def test_auto_sync_spot_portfolio_to_root(self, mock_db, test_email):
        from services.wallet import get_wallet
        get_wallet(test_email)

        mock_db.wallets.update_one(
            {"email": test_email},
            {"$set": {
                "portfolio": {},
                "sub_wallets.spot.portfolio": {"TSLA": {"quantity": 5, "average_price": 200.0}},
            }},
        )

        healed = get_wallet(test_email)
        assert "TSLA" in healed["portfolio"]
        assert healed["portfolio"]["TSLA"]["quantity"] == 5


class TestWalletBalance:
    """Actualización atómica de balances (root + spot sincronizados)."""

    def test_deposit_updates_both_balances(self, mock_db, test_email):
        from services.wallet import get_wallet, update_balance
        get_wallet(test_email)

        assert update_balance(test_email, 500.0, "spot") is True
        wallet = get_wallet(test_email)
        assert wallet["balance"] == 10500.0
        assert wallet["sub_wallets"]["spot"]["balance"] == 10500.0

    def test_withdrawal_reduces_both_balances(self, mock_db, test_email):
        from services.wallet import get_wallet, update_balance
        get_wallet(test_email)

        update_balance(test_email, -200.0, "spot")
        wallet = get_wallet(test_email)
        assert wallet["balance"] == 9800.0
        assert wallet["sub_wallets"]["spot"]["balance"] == 9800.0

    def test_multiple_operations_accumulate(self, mock_db, test_email):
        from services.wallet import get_wallet, update_balance
        get_wallet(test_email)

        update_balance(test_email, 500.0, "spot")   # 10500
        update_balance(test_email, -200.0, "spot")  # 10300
        update_balance(test_email, 100.0, "spot")   # 10400
        wallet = get_wallet(test_email)
        assert wallet["balance"] == 10400.0
        assert wallet["sub_wallets"]["spot"]["balance"] == 10400.0


class TestWalletBuyStock:
    """Compra de acciones: descuento de saldo y precio promedio ponderado."""

    def test_basic_buy_debits_balance_and_records_portfolio(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock
        get_wallet(test_email)

        success, msg = buy_stock(test_email, "AAPL", 2, 150.0)
        assert success is True
        assert "exitosa" in msg.lower()

        wallet = get_wallet(test_email)
        assert wallet["balance"] == 9700.0
        assert wallet["portfolio"]["AAPL"]["quantity"] == 2
        assert wallet["portfolio"]["AAPL"]["average_price"] == 150.0
        assert wallet["sub_wallets"]["spot"]["portfolio"]["AAPL"]["quantity"] == 2

    def test_weighted_average_price_on_multiple_buys(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock
        get_wallet(test_email)

        buy_stock(test_email, "AAPL", 2, 150.0)  # 2 @ 150
        buy_stock(test_email, "aapl", 1, 180.0)  # 1 @ 180 → avg = (300+180)/3 = 160

        wallet = get_wallet(test_email)
        assert wallet["balance"] == 9520.0
        assert wallet["portfolio"]["AAPL"]["quantity"] == 3
        assert wallet["portfolio"]["AAPL"]["average_price"] == 160.0

    def test_buy_rejected_when_balance_insufficient(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock
        get_wallet(test_email)

        success, msg = buy_stock(test_email, "AAPL", 100, 200.0)  # 20 000 > 10 000
        assert success is False
        assert "insuficiente" in msg.lower()

    def test_ticker_normalized_to_uppercase(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock
        get_wallet(test_email)

        buy_stock(test_email, "msft", 3, 100.0)
        wallet = get_wallet(test_email)
        assert "MSFT" in wallet["portfolio"]
        assert "msft" not in wallet["portfolio"]


class TestWalletSellStock:
    """Venta parcial, total y rechazo de ventas inválidas."""

    def test_partial_sell_reduces_quantity(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock, sell_stock
        get_wallet(test_email)
        buy_stock(test_email, "MSFT", 5, 200.0)  # saldo: 9000

        success, msg = sell_stock(test_email, "MSFT", 2, 220.0)  # +440 → 9440
        assert success is True and "exitosa" in msg.lower()

        wallet = get_wallet(test_email)
        assert wallet["balance"] == 9440.0
        assert wallet["portfolio"]["MSFT"]["quantity"] == 3
        assert wallet["portfolio"]["MSFT"]["average_price"] == 200.0

    def test_full_sell_removes_ticker_completely(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock, sell_stock
        get_wallet(test_email)
        buy_stock(test_email, "MSFT", 5, 200.0)
        sell_stock(test_email, "MSFT", 2, 220.0)
        success, _ = sell_stock(test_email, "msft", 3, 250.0)
        assert success is True

        wallet = get_wallet(test_email)
        assert wallet["balance"] == 10190.0
        assert "MSFT" not in wallet["portfolio"]
        assert "MSFT" not in wallet["sub_wallets"]["spot"]["portfolio"]

    def test_sell_rejected_when_quantity_insufficient(self, mock_db, test_email):
        from services.wallet import get_wallet, buy_stock, sell_stock
        get_wallet(test_email)
        buy_stock(test_email, "NVDA", 2, 100.0)

        success, msg = sell_stock(test_email, "NVDA", 5, 120.0)
        assert success is False
        assert "No tienes suficientes acciones" in msg

    def test_sell_rejected_for_unowned_ticker(self, mock_db, test_email):
        from services.wallet import get_wallet, sell_stock
        get_wallet(test_email)

        success, msg = sell_stock(test_email, "TSLA", 1, 200.0)
        assert success is False
        assert "No tienes suficientes acciones" in msg


class TestWalletTransfer:
    """Transferencias entre sub-billeteras."""

    def test_transfer_spot_to_earn(self, mock_db, test_email):
        from services.wallet import get_wallet, transfer_between_subwallets
        get_wallet(test_email)

        success, msg = transfer_between_subwallets(test_email, "spot", "earn", 500.0)
        assert success is True and "exitosa" in msg.lower()

        wallet = get_wallet(test_email)
        assert wallet["sub_wallets"]["spot"]["balance"] == 9500.0
        assert wallet["sub_wallets"]["earn"]["balance"] == 500.0

    def test_transfer_rejected_when_insufficient(self, mock_db, test_email):
        from services.wallet import get_wallet, transfer_between_subwallets
        get_wallet(test_email)

        success, msg = transfer_between_subwallets(test_email, "earn", "spot", 500.0)
        assert success is False and "insuficiente" in msg.lower()

    def test_transfer_rejected_for_negative_amount(self, mock_db, test_email):
        from services.wallet import get_wallet, transfer_between_subwallets
        get_wallet(test_email)

        success, _ = transfer_between_subwallets(test_email, "spot", "earn", -100.0)
        assert success is False


class TestWalletInfoEndpoint:
    """Endpoint GET /wallet/info: cálculo de PnL, equity y edge cases."""

    @patch("api.wallet.get_stock_info")
    def test_pnl_calculation(self, mock_stock_info, mock_db, test_email, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        from services.wallet import get_wallet, buy_stock

        mock_db.users.insert_one({"email": test_email, "name": "Investor"})
        get_wallet(test_email)
        buy_stock(test_email, "AAPL", 2, 150.0)  # 2 acciones @ 150 → saldo 9700

        mock_stock_info.return_value = {"price": 160.0, "change": 5.0, "volume": 1_000_000}

        res = TestClient(app).get("/wallet/info", headers=auth_headers)
        assert res.status_code == 200

        w = res.json()["wallet"]
        assert w["balance"] == 9700.0
        item = w["portfolio_details"][0]
        assert item["ticker"] == "AAPL"
        assert item["pnl_abs"] == 20.0       # 2 * (160 - 150)
        assert item["pnl_pct"] == 6.67
        assert w["total_equity"] == 10020.0  # 9700 + 2*160

    @patch("api.wallet.get_stock_info")
    def test_none_change_does_not_crash(self, mock_stock_info, mock_db, test_email, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        from services.wallet import get_wallet, buy_stock

        mock_db.users.insert_one({"email": test_email, "name": "Investor"})
        get_wallet(test_email)
        buy_stock(test_email, "GOOGL", 1, 100.0)

        mock_stock_info.return_value = {"price": 110.0, "change": None, "volume": 500_000}

        res = TestClient(app).get("/wallet/info", headers=auth_headers)
        assert res.status_code == 200
        assert res.json()["wallet"]["portfolio_details"][0]["ticker"] == "GOOGL"

    @patch("api.wallet.get_stock_info")
    def test_zero_quantity_assets_excluded(self, mock_stock_info, mock_db, test_email, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        from services.wallet import get_wallet, buy_stock, sell_stock

        mock_db.users.insert_one({"email": test_email, "name": "Investor"})
        get_wallet(test_email)
        buy_stock(test_email, "AAPL", 2, 100.0)
        sell_stock(test_email, "AAPL", 2, 110.0)  # venta total

        mock_stock_info.return_value = {"price": 110.0, "change": 0.0, "volume": 100_000}

        res = TestClient(app).get("/wallet/info", headers=auth_headers)
        assert res.status_code == 200
        details = res.json()["wallet"]["portfolio_details"]
        assert all(item["ticker"] != "AAPL" for item in details)


class TestWalletDepositEndpoint:
    """Endpoint POST /wallet/deposit."""

    def test_valid_deposit(self, mock_db, test_email, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        from services.wallet import get_wallet

        mock_db.users.insert_one({"email": test_email, "name": "Investor"})
        get_wallet(test_email)

        res = TestClient(app).post("/wallet/deposit?amount=500", headers=auth_headers)
        assert res.status_code == 200
        assert res.json()["status"] == "success"
        wallet = get_wallet(test_email)
        assert wallet["balance"] == 10500.0
        assert wallet["sub_wallets"]["spot"]["balance"] == 10500.0

    def test_negative_deposit_returns_error(self, mock_db, test_email, auth_headers):
        from fastapi.testclient import TestClient
        from main import app
        from services.wallet import get_wallet

        mock_db.users.insert_one({"email": test_email, "name": "Investor"})
        get_wallet(test_email)

        res = TestClient(app).post("/wallet/deposit?amount=-100", headers=auth_headers)
        assert res.status_code == 200
        assert res.json()["status"] == "error"
        assert get_wallet(test_email)["balance"] == 10000.0  # sin cambios
