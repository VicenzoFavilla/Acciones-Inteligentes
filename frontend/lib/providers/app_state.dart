import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'dart:convert';
import '../core/api_client.dart';
import '../config/api_config.dart';
import '../models/stock_model.dart';

class AppState extends ChangeNotifier {
  bool _isProMode = false;
  bool get isProMode => _isProMode;

  // --- Watchlist (Single Source of Truth) ---
  List<StockModel> _watchlist = [];
  List<StockModel> get watchlist => _watchlist;
  bool _isLoadingWatchlist = false;
  bool get isLoadingWatchlist => _isLoadingWatchlist;

  // --- Wallet & Portfolio (Single Source of Truth) ---
  double _balance = 0.0;
  double get balance => _balance;
  double _totalEquity = 0.0;
  double get totalEquity => _totalEquity;
  double _dailyPnl = 0.0;
  double get dailyPnl => _dailyPnl;
  double _dailyPnlPct = 0.0;
  double get dailyPnlPct => _dailyPnlPct;
  List<Map<String, dynamic>> _portfolioDetails = [];
  List<Map<String, dynamic>> get portfolioDetails => _portfolioDetails;
  List<String> get portfolioTickers => _portfolioDetails
      .where((p) => ((p['quantity'] as num?)?.toInt() ?? 0) > 0)
      .map((p) => (p['ticker'] ?? '').toString())
      .where((t) => t.isNotEmpty)
      .toList();

  bool _isLoadingWallet = false;
  bool get isLoadingWallet => _isLoadingWallet;
  String? _walletError;
  String? get walletError => _walletError;

  void toggleProMode() {
    _isProMode = !_isProMode;
    notifyListeners();
    _saveSettings();
  }

  Future<void> fetchWallet() async {
    final prefs = await SharedPreferences.getInstance();
    final token = prefs.getString('auth_token');
    if (token == null || token.isEmpty) {
      _isLoadingWallet = false;
      notifyListeners();
      return;
    }

    _isLoadingWallet = true;
    _walletError = null;
    notifyListeners();

    try {
      final response = await ApiClient.get('/wallet/info');
      if (response.statusCode == 200) {
        final data = json.decode(response.body) as Map<String, dynamic>;
        final wallet = (data['wallet'] as Map<String, dynamic>?) ?? {};
        _balance = (wallet['balance'] as num?)?.toDouble() ?? 0.0;
        _totalEquity = (wallet['total_equity'] as num?)?.toDouble() ?? 0.0;
        _dailyPnl = (wallet['daily_pnl'] as num?)?.toDouble() ?? 0.0;
        _dailyPnlPct = (wallet['daily_pnl_pct'] as num?)?.toDouble() ?? 0.0;
        _portfolioDetails = (wallet['portfolio_details'] as List? ?? [])
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
      } else {
        _walletError = 'Error del servidor (${response.statusCode})';
      }
    } catch (e) {
      debugPrint("Error fetching wallet: $e");
      _walletError = 'No se pudo cargar la billetera';
    } finally {
      _isLoadingWallet = false;
      notifyListeners();
    }
  }

  Future<Map<String, dynamic>> depositFunds(double amount) async {
    try {
      final uri = ApiConfig.buildUri('/wallet/deposit', {'amount': amount.toString()});
      final pathWithQuery = '${uri.path}?${uri.query}';
      final response = await ApiClient.post(pathWithQuery);
      final data = json.decode(response.body) as Map<String, dynamic>;
      if (response.statusCode == 200 && data['status'] == 'success') {
        await fetchWallet();
        return {'success': true, 'message': data['message'] ?? 'Depósito exitoso'};
      }
      return {
        'success': false,
        'message': data['message'] ?? data['detail'] ?? 'Error al depositar',
      };
    } catch (e) {
      debugPrint("Error depositing: $e");
      return {'success': false, 'message': 'Error de conexión al depositar'};
    }
  }

  Future<Map<String, dynamic>> buyStock(String ticker, int quantity) async {
    try {
      final uri = ApiConfig.buildUri('/trade/buy', {
        'ticker': ticker.toUpperCase(),
        'quantity': quantity.toString(),
      });
      final response = await ApiClient.post('${uri.path}?${uri.query}');
      final data = json.decode(response.body) as Map<String, dynamic>;
      if (response.statusCode == 200 && data['status'] == 'success') {
        await fetchWallet();
        return {'success': true, 'message': data['message'] ?? 'Compra exitosa'};
      }
      return {
        'success': false,
        'message': data['message'] ?? data['detail'] ?? 'Error al comprar',
      };
    } catch (e) {
      debugPrint("Error buying stock: $e");
      return {'success': false, 'message': 'Error de conexión al comprar'};
    }
  }

  Future<Map<String, dynamic>> sellStock(String ticker, int quantity) async {
    try {
      final uri = ApiConfig.buildUri('/trade/sell', {
        'ticker': ticker.toUpperCase(),
        'quantity': quantity.toString(),
      });
      final response = await ApiClient.post('${uri.path}?${uri.query}');
      final data = json.decode(response.body) as Map<String, dynamic>;
      if (response.statusCode == 200 && data['status'] == 'success') {
        await fetchWallet();
        return {'success': true, 'message': data['message'] ?? 'Venta exitosa'};
      }
      return {
        'success': false,
        'message': data['message'] ?? data['detail'] ?? 'Error al vender',
      };
    } catch (e) {
      debugPrint("Error selling stock: $e");
      return {'success': false, 'message': 'Error de conexión al vender'};
    }
  }

  Future<void> fetchWatchlist() async {
    final prefs = await SharedPreferences.getInstance();
    final token = prefs.getString('auth_token');
    if (token == null || token.isEmpty) {
      _isLoadingWatchlist = false;
      notifyListeners();
      return;
    }

    _isLoadingWatchlist = true;
    notifyListeners();

    try {
      final response = await ApiClient.get('/user/watchlist');
      if (response.statusCode == 200) {
        final rawList = json.decode(response.body)['watchlist'] as List? ?? [];
        _watchlist = rawList
            .whereType<Map>()
            .map((i) => StockModel.fromJson(Map<String, dynamic>.from(i)))
            .toList();
      }
    } catch (e) {
      debugPrint("Error fetching watchlist: $e");
    } finally {
      _isLoadingWatchlist = false;
      notifyListeners();
    }
  }

  Future<bool> toggleWatchlist(String ticker) async {
    final prefs = await SharedPreferences.getInstance();
    final token = prefs.getString('auth_token');
    if (token == null || token.isEmpty) return false;

    ticker = ticker.toUpperCase();
    final isFav = _watchlist.any((stock) => stock.ticker == ticker);

    // Optimistic update
    if (isFav) {
      _watchlist.removeWhere((stock) => stock.ticker == ticker);
    } else {
      _watchlist.add(
        StockModel(
          ticker: ticker,
          nombre: ticker,
          precio: 0.0,
          variacion: 0.0,
          colorGreen: true,
          volumen: 0.0,
          marketCap: 0.0,
          history: <double>[],
        ),
      );
    }
    notifyListeners();

    try {
      final response = isFav
          ? await ApiClient.delete('/user/watchlist/$ticker')
          : await ApiClient.post('/user/watchlist/$ticker');

      if (response.statusCode != 200) {
        await fetchWatchlist();
        return false;
      }
      return true;
    } catch (e) {
      await fetchWatchlist();
      return false;
    }
  }

  void updateWatchlistFromSocket(Map<String, dynamic> update) {
    bool changed = false;
    for (final stock in _watchlist) {
      if (stock.ticker == update['ticker']) {
        stock.updateFromSocket(update);
        changed = true;
      }
    }
    if (changed) notifyListeners();
  }

  Future<void> clearSession() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('auth_token');
    await prefs.remove('user_email');
    await prefs.remove('user_name');
    _balance = 0.0;
    _totalEquity = 0.0;
    _dailyPnl = 0.0;
    _dailyPnlPct = 0.0;
    _portfolioDetails = [];
    _watchlist = [];
    _walletError = null;
    notifyListeners();
  }

  Future<void> loadSettings() async {
    final prefs = await SharedPreferences.getInstance();
    _isProMode = prefs.getBool('is_pro_mode') ?? false;
    notifyListeners();
  }

  Future<void> _saveSettings() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool('is_pro_mode', _isProMode);
  }
}
