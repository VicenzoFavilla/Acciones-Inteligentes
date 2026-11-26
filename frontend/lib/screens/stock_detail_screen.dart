import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:http/http.dart' as http;
import 'dart:convert';
import 'package:candlesticks/candlesticks.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:provider/provider.dart';
import '../config/api_config.dart';
import '../providers/app_state.dart';
import '../widgets/trading_view_chart.dart';
import '../widgets/order_book.dart';
import '../widgets/price_ticker.dart';

class StockDetailScreen extends StatefulWidget {
  final String ticker;
  const StockDetailScreen({super.key, required this.ticker});

  @override
  State<StockDetailScreen> createState() => _StockDetailScreenState();
}

class _StockDetailScreenState extends State<StockDetailScreen> {
  bool isLoading = true;
  String _selectedPeriod = '1mo';
  Map<String, dynamic>? data;
  List<dynamic> _news = [];

  @override
  void initState() {
    super.initState();
    _fetchData();
  }

  Future<void> _fetchData([String? period]) async {
    final p = period ?? _selectedPeriod;
    if (mounted) {
      setState(() {
        isLoading = true;
        _selectedPeriod = p;
      });
    }
    try {
      final response = await http.get(
        ApiConfig.buildUri('/predict/${widget.ticker}', {'period': p}),
      );
      if (response.statusCode == 200 && mounted) {
        List<dynamic> latestNews = [];
        try {
          final newsResponse = await http.get(
            ApiConfig.buildUri('/agent/news/${widget.ticker}', {'limit': 5}),
          );
          if (newsResponse.statusCode == 200) {
            final newsPayload = json.decode(newsResponse.body) as Map<String, dynamic>;
            latestNews = newsPayload['news'] is List
                ? newsPayload['news'] as List<dynamic>
                : [];
          }
        } catch (_) {
          // La recomendación de precio debe seguir disponible si el feed falla.
        }
        setState(() {
          data = json.decode(response.body);
          _news = latestNews;
          isLoading = false;
        });
      } else if (mounted) {
        setState(() => isLoading = false);
      }
    } catch (e) {
      if (mounted) setState(() => isLoading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Theme.of(context).cardColor,
        elevation: 0,
        iconTheme: IconThemeData(
          color: Theme.of(context).textTheme.bodyLarge?.color,
        ),
        title: Text(
          widget.ticker,
          style: TextStyle(color: Theme.of(context).textTheme.bodyLarge?.color),
        ),
        actions: [
          Consumer<AppState>(
            builder: (context, appState, _) {
              final isFav = appState.watchlist.any(
                (s) => s.ticker.toUpperCase() == widget.ticker.toUpperCase(),
              );
              return IconButton(
                icon: Icon(
                  isFav ? Icons.star : Icons.star_border,
                  color: isFav ? Colors.amber : Colors.grey,
                ),
                onPressed: () async {
                  final success = await appState.toggleWatchlist(widget.ticker);
                  if (!success && context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(
                        content: Text('Error al actualizar favoritos'),
                        backgroundColor: Colors.red,
                      ),
                    );
                  }
                },
              );
            },
          ),
        ],
      ),
      backgroundColor: Theme.of(context).scaffoldBackgroundColor,
      body: isLoading
          ? const Center(child: CircularProgressIndicator())
          : data == null
          ? const Center(child: Text("No se pudo cargar la información"))
          : _buildDetailContent(),
    );
  }

  Widget _buildDetailContent() {
    final bool isPro = Provider.of<AppState>(context).isProMode;

    return SingleChildScrollView(
      padding: EdgeInsets.all(isPro ? 10 : 25),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _buildHeaderCard(isPro),
          if (isPro) ...[
            const SizedBox(height: 20),
            OrderBook(
              basePrice: (data!['precio'] ?? data!['price'] ?? 0.0).toDouble(),
            ),
          ],
          const SizedBox(height: 25),
          Text(
            "AI Analysis",
            style: GoogleFonts.poppins(
              fontSize: 18,
              fontWeight: FontWeight.bold,
              color: Colors.white,
            ),
          ),
          const SizedBox(height: 15),
          _buildAIRecommendationCard(),
          if (_news.isNotEmpty) ...[
            const SizedBox(height: 24),
            _buildNewsSection(),
          ],
          const SizedBox(height: 40),
          _buildDecisionButtons(),
        ],
      ),
    );
  }

  Widget _buildHeaderCard(bool isPro) {
    var priceValue = (data!['precio'] ?? data!['price'] ?? 0.0);
    double price = priceValue is String
        ? double.parse(priceValue)
        : (priceValue as num).toDouble();

    final List ohlcRaw = data!['ohlc'] is List ? data!['ohlc'] : [];
    final List<Candle> candles = [];

    for (var e in ohlcRaw) {
      try {
        candles.add(
          Candle(
            date: DateTime.parse(e['date']),
            high: (e['high'] as num).toDouble(),
            low: (e['low'] as num).toDouble(),
            open: (e['open'] as num).toDouble(),
            close: (e['close'] as num).toDouble(),
            volume: (e['volume'] as num).toDouble(),
          ),
        );
      } catch (err) {
        debugPrint("Error parsing candle: $err");
      }
    }

    final List<Candle> processedCandles = candles.reversed.toList();

    return Container(
      padding: EdgeInsets.all(isPro ? 10 : 25),
      decoration: BoxDecoration(
        color: Theme.of(context).cardColor,
        borderRadius: BorderRadius.circular(25),
      ),
      child: Column(
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                widget.ticker,
                style: GoogleFonts.poppins(
                  fontSize: isPro ? 24 : 35,
                  fontWeight: FontWeight.bold,
                  color: Colors.white,
                ),
              ),
              PriceTicker(
                price: price,
                fontSize: isPro ? 20 : 28,
                color: Colors.lightBlueAccent,
              ),
            ],
          ),
          const SizedBox(height: 15),
          _buildTimeframeSelector(),
          const SizedBox(height: 15),
          SizedBox(
            height: isPro ? 450 : 350,
            child: isPro
                ? TradingViewChart(ticker: widget.ticker)
                : processedCandles.length >= 2
                ? RepaintBoundary(
                    // El hover sólo repinta el lienzo de velas, no toda la pantalla.
                    child: Theme(
                      data: ThemeData.dark(),
                      child: Candlesticks(
                        key: ValueKey("${widget.ticker}_$_selectedPeriod"),
                        candles: processedCandles,
                      ),
                    ),
                  )
                : const Center(
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(Icons.show_chart, size: 50, color: Colors.grey),
                        SizedBox(height: 10),
                        Text(
                          "Datos insuficientes para el gráfico",
                          style: TextStyle(color: Colors.grey),
                        ),
                      ],
                    ),
                  ),
          ),
        ],
      ),
    );
  }

  Widget _buildTimeframeSelector() {
    final periods = [
      {'label': '1D', 'value': '1d'},
      {'label': '5D', 'value': '5d'},
      {'label': '15D', 'value': '15d'},
      {'label': '1M', 'value': '1mo'},
      {'label': '6M', 'value': '6mo'},
      {'label': '1A', 'value': '1y'},
    ];

    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: periods.map((p) {
          final isSelected = _selectedPeriod == p['value'];
          return Padding(
            padding: const EdgeInsets.only(right: 8.0),
            child: ChoiceChip(
              label: Text(
                p['label']!,
                style: GoogleFonts.poppins(
                  fontSize: 12,
                  color: isSelected ? Colors.white : Colors.grey,
                  fontWeight: isSelected ? FontWeight.bold : FontWeight.normal,
                ),
              ),
              selected: isSelected,
              onSelected: (selected) {
                if (selected) _fetchData(p['value']);
              },
              selectedColor: Colors.lightBlueAccent,
              backgroundColor: const Color(0xFF2A2A2A),
              checkmarkColor: Colors.white,
              padding: const EdgeInsets.symmetric(horizontal: 4),
            ),
          );
        }).toList(),
      ),
    );
  }

  Widget _buildAIRecommendationCard() {
    final String rawRec = (data!['recomendacion'] ?? 'esperar')
        .toString()
        .toLowerCase();

    // "no_comprar" también contiene "comprar"; tratarlo como una señal no alcista.
    final bool isBuy = rawRec.contains("comprar") &&
        !rawRec.contains("no_comprar") &&
        !rawRec.contains("no comprar");

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: isBuy
            ? const Color(0xFF1B5E20).withValues(alpha: 0.2)
            : const Color(0xFFBF360C).withValues(alpha: 0.2),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(
          color: isBuy
              ? Colors.greenAccent.withValues(alpha: 0.3)
              : Colors.redAccent.withValues(alpha: 0.3),
        ),
      ),
      child: Row(
        children: [
          Icon(
            Icons.auto_awesome,
            color: isBuy ? Colors.greenAccent : Colors.redAccent,
          ),
          const SizedBox(width: 15),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  "ANÁLISIS DE IA",
                  style: GoogleFonts.poppins(
                    fontSize: 12,
                    fontWeight: FontWeight.bold,
                    color: Colors.grey[400],
                  ),
                ),
                Text(
                  rawRec.toUpperCase(),
                  style: GoogleFonts.poppins(
                    fontWeight: FontWeight.bold,
                    fontSize: 18,
                    color: isBuy ? Colors.greenAccent : Colors.redAccent,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildNewsSection() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Noticias analizadas por el agente',
          style: GoogleFonts.poppins(
            fontSize: 18,
            fontWeight: FontWeight.bold,
            color: Colors.white,
          ),
        ),
        const SizedBox(height: 10),
        ..._news.map((item) {
          final news = item is Map ? item : <String, dynamic>{};
          return Container(
            width: double.infinity,
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: Theme.of(context).cardColor,
              borderRadius: BorderRadius.circular(14),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  (news['title'] ?? 'Sin título').toString(),
                  style: GoogleFonts.poppins(fontWeight: FontWeight.w600, color: Colors.white),
                ),
                const SizedBox(height: 4),
                Text(
                  (news['source'] ?? 'Fuente no disponible').toString(),
                  style: const TextStyle(color: Colors.grey, fontSize: 12),
                ),
              ],
            ),
          );
        }),
      ],
    );
  }

  Widget _buildDecisionButtons() {
    return Row(
      children: [
        Expanded(
          child: OutlinedButton(
            onPressed: () => _handleDecision("no compré"),
            style: OutlinedButton.styleFrom(
              side: const BorderSide(color: Colors.white24),
              foregroundColor: Colors.white70,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
            ),
            child: const Text("No comprar"),
          ),
        ),
        const SizedBox(width: 15),
        Expanded(
          child: ElevatedButton(
            onPressed: _showBuyDialog,
            style: ElevatedButton.styleFrom(
              backgroundColor: Colors.lightBlueAccent,
              foregroundColor: Colors.white,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
            ),
            child: const Text("Comprar"),
          ),
        ),
      ],
    );
  }

  Future<void> _handleDecision(String decision) async {
    try {
      await http.post(
        ApiConfig.buildUri('/decision'),
        headers: {'Content-Type': 'application/json'},
        body: json.encode({'ticker': widget.ticker, 'decision': decision}),
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Decisión registrada: $decision'),
            backgroundColor: Colors.lightBlueAccent,
          ),
        );
      }
    } catch (e) {
      debugPrint("Error saving decision: $e");
    }
  }

  void _showBuyDialog() {
    final TextEditingController qtyController = TextEditingController(
      text: "1",
    );
    final rawPrice = data?['precio'] ?? data?['price'] ?? 0.0;
    final double currentPrice = rawPrice is String
        ? (double.tryParse(rawPrice) ?? 0.0)
        : (rawPrice as num).toDouble();

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Comprar ${widget.ticker}'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              "Precio actual: \$${currentPrice.toStringAsFixed(2)}",
            ),
            const SizedBox(height: 15),
            TextField(
              controller: qtyController,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(
                labelText: "Cantidad de acciones",
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancelar'),
          ),
          ElevatedButton(
            onPressed: () {
              final int? qty = int.tryParse(qtyController.text);
              if (qty != null && qty > 0) {
                Navigator.pop(ctx);
                _executeTrade(qty);
              }
            },
            child: const Text('Comprar ahora'),
          ),
        ],
      ),
    );
  }

  Future<void> _executeTrade(int quantity) async {
    final prefs = await SharedPreferences.getInstance();
    final token = prefs.getString('auth_token');

    if (token == null || token.isEmpty) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Debes iniciar sesión para operar'),
            backgroundColor: Colors.red,
          ),
        );
      }
      return;
    }

    final result = await context.read<AppState>().buyStock(widget.ticker, quantity);
    if (!mounted) return;
    final bool ok = result['success'] == true;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(result['message']?.toString() ?? 'Operación completada'),
        backgroundColor: ok ? Colors.green : Colors.red,
      ),
    );
    if (ok) {
      _handleDecision("compré");
    }
  }
}
