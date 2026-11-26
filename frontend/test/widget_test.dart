import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:frontend/main.dart';
import 'package:frontend/models/stock_model.dart';
import 'package:frontend/providers/app_state.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  testWidgets('App compiles and shows MaterialApp smoke test', (WidgetTester tester) async {
    await tester.pumpWidget(const MyApp());
    expect(find.byType(MaterialApp), findsOneWidget);
  });

  test('StockModel.fromJson parses snake_case and camelCase fields safely', () {
    final stock = StockModel.fromJson({
      'ticker': 'AAPL',
      'nombre': 'Apple Inc.',
      'precio': 210.5,
      'variacion': -1.25,
      'color_green': false,
      'volumen': 123456,
      'market_cap': 3000000000000,
      'history': [208.0, null, 210.5],
    });

    expect(stock.ticker, 'AAPL');
    expect(stock.nombre, 'Apple Inc.');
    expect(stock.precio, 210.5);
    expect(stock.variacion, -1.25);
    expect(stock.colorGreen, isFalse);
    expect(stock.history, [208.0, 210.5]);
  });

  test('StockModel.updateFromSocket handles backend Spanish keys (precio/variacion)', () {
    final stock = StockModel(
      ticker: 'NVDA',
      nombre: 'NVIDIA',
      precio: 100.0,
      variacion: 0.0,
      colorGreen: true,
      volumen: 1000,
      marketCap: 0,
      history: [],
    );

    stock.updateFromSocket({
      'ticker': 'NVDA',
      'precio': 135.75,
      'variacion': -2.5,
      'color_green': false,
    });

    expect(stock.precio, 135.75);
    expect(stock.variacion, -2.5);
    expect(stock.colorGreen, isFalse);
  });

  test('AppState.updateWatchlistFromSocket updates matching ticker in watchlist', () {
    final appState = AppState();
    appState.watchlist.add(
      StockModel(
        ticker: 'MSFT',
        nombre: 'Microsoft',
        precio: 400.0,
        variacion: 1.0,
        colorGreen: true,
        volumen: 0,
        marketCap: 0,
        history: [],
      ),
    );

    appState.updateWatchlistFromSocket({
      'ticker': 'MSFT',
      'precio': 420.5,
      'variacion': 2.3,
    });

    expect(appState.watchlist.first.precio, 420.5);
    expect(appState.watchlist.first.variacion, 2.3);
  });

  test('AppState.clearSession resets wallet, watchlist and prefs', () async {
    SharedPreferences.setMockInitialValues({
      'auth_token': 'tok',
      'user_email': 'a@b.com',
      'user_name': 'User',
    });
    final appState = AppState();
    appState.watchlist.add(
      StockModel(
        ticker: 'AAPL',
        nombre: 'Apple',
        precio: 200,
        variacion: 1,
        colorGreen: true,
        volumen: 0,
        marketCap: 0,
        history: [],
      ),
    );

    await appState.clearSession();
    final prefs = await SharedPreferences.getInstance();

    expect(appState.watchlist, isEmpty);
    expect(appState.balance, 0.0);
    expect(appState.totalEquity, 0.0);
    expect(prefs.getString('auth_token'), isNull);
    expect(prefs.getString('user_email'), isNull);
    expect(prefs.getString('user_name'), isNull);
  });
}
