"""
conftest.py para test_back: parchea get_db con mongomock ANTES de importar
cualquier módulo de la aplicación, evitando conexiones reales a MongoDB.
"""
import sys
import os
import pytest
from unittest.mock import patch, MagicMock
from mongomock import MongoClient as MockMongoClient

# ──────────────────────────────────────────────────────────────
# Asegurar que el directorio backend esté en sys.path
# ──────────────────────────────────────────────────────────────
test_back_dir = os.path.abspath(os.path.dirname(__file__))
test_dir      = os.path.abspath(os.path.join(test_back_dir, ".."))
backend_dir   = os.path.abspath(os.path.join(test_dir, ".."))
root_dir      = os.path.abspath(os.path.join(backend_dir, ".."))

for p in [backend_dir, test_dir, root_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

# ──────────────────────────────────────────────────────────────
# Parche GLOBAL a nivel de módulo para bloquear conexiones reales.
# Se aplica ANTES de que pytest importe los archivos de test.
# ──────────────────────────────────────────────────────────────
_mock_mongo_client = MockMongoClient()
_mock_db = _mock_mongo_client["acciones_test"]

def _get_mock_db():
    return _mock_db

# Parchear en todos los módulos que pueden llamar a get_db durante la importación
_db_patch_targets = [
    "config.db.get_db",
    "services.wallet.get_db",
    "api.wallet.get_db",
    "api.trading.get_db",
    "api.auth.get_db",
    "api.stocks.get_db",
    "api.agent.get_db",
]

# Parche de scheduler y alman_model para evitar conexiones durante colección
_scheduler_patch = patch("services.scheduler.cargar_modelo_de_mongo", return_value=None)
_scheduler_patch.start()

_db_patches = [patch(target, side_effect=_get_mock_db) for target in _db_patch_targets]
for p in _db_patches:
    try:
        p.start()
    except Exception:
        pass  # Si el módulo aún no fue importado, el parche se aplica igual

# ──────────────────────────────────────────────────────────────
# Fixtures compartidas
# ──────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def mock_db_session():
    """Base de datos mongomock compartida por toda la sesión de tests."""
    return _mock_db


@pytest.fixture(autouse=True)
def reset_mock_db():
    """Limpia todas las colecciones antes de cada test para aislamiento."""
    _mock_db.wallets.drop()
    _mock_db.transactions.drop()
    _mock_db.users.drop()
    _mock_db.orders.drop()
    yield
    # Post-test: nada extra necesario


@pytest.fixture
def mock_db(reset_mock_db):
    """Fixture de base de datos mongomock para tests individuales."""
    return _mock_db


@pytest.fixture
def test_email():
    return "investor@test.com"


@pytest.fixture
def test_token(test_email):
    from services.auth import create_access_token
    return create_access_token(data={"sub": test_email})


@pytest.fixture
def auth_headers(test_token):
    return {"Authorization": f"Bearer {test_token}"}
