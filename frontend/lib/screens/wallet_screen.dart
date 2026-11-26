import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:provider/provider.dart';
import '../providers/app_state.dart';
import 'stock_detail_screen.dart';

class WalletScreen extends StatefulWidget {
  const WalletScreen({super.key});

  @override
  State<WalletScreen> createState() => _WalletScreenState();
}

class _WalletScreenState extends State<WalletScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        context.read<AppState>().fetchWallet();
      }
    });
  }

  Future<void> _depositFunds(double amount) async {
    final result = await context.read<AppState>().depositFunds(amount);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(result['message']?.toString() ?? 'Operación completada'),
        backgroundColor: result['success'] == true ? Colors.green : Colors.red,
      ),
    );
  }

  void _showDepositDialog() {
    final TextEditingController amountController = TextEditingController();
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Depositar Fondos'),
        content: TextField(
          controller: amountController,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(hintText: "Monto a depositar"),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancelar')),
          ElevatedButton(
            onPressed: () {
              final double? amount = double.tryParse(amountController.text.replaceAll(',', '.'));
              if (amount != null && amount > 0) {
                Navigator.pop(ctx);
                _depositFunds(amount);
              } else {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(
                    content: Text('Ingresá un monto válido mayor a 0'),
                    backgroundColor: Colors.red,
                  ),
                );
              }
            },
            child: const Text('Depositar'),
          ),
        ],
      ),
    );
  }

  Future<void> _sellStock(String ticker, int quantity) async {
    final result = await context.read<AppState>().sellStock(ticker, quantity);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(result['message']?.toString() ?? 'Operación completada'),
        backgroundColor: result['success'] == true ? Colors.green : Colors.red,
      ),
    );
  }

  void _showSellDialog(String ticker, int maxQuantity) {
    final TextEditingController quantityController = TextEditingController();
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Vender $ticker'),
        content: TextField(
          controller: quantityController,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(hintText: "Cantidad (Máx: $maxQuantity)"),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancelar')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(backgroundColor: Colors.redAccent, foregroundColor: Colors.white),
            onPressed: () {
              final int? quantity = int.tryParse(quantityController.text);
              if (quantity != null && quantity > 0 && quantity <= maxQuantity) {
                Navigator.pop(ctx);
                _sellStock(ticker, quantity);
              } else {
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(
                    content: Text('Ingresá una cantidad entre 1 y $maxQuantity'),
                    backgroundColor: Colors.red,
                  ),
                );
              }
            },
            child: const Text('Vender'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Consumer<AppState>(
      builder: (context, appState, _) {
        final bool showFullSpinner = appState.isLoadingWallet &&
            appState.totalEquity == 0.0 &&
            appState.balance == 0.0 &&
            appState.portfolioDetails.isEmpty;

        return Scaffold(
          backgroundColor: Theme.of(context).scaffoldBackgroundColor,
          appBar: AppBar(
            title: Text("Mi Billetera", style: GoogleFonts.poppins(fontWeight: FontWeight.bold)),
            actions: [
              IconButton(
                icon: const Icon(Icons.refresh),
                tooltip: "Actualizar",
                onPressed: appState.isLoadingWallet ? null : () => appState.fetchWallet(),
              ),
            ],
          ),
          body: showFullSpinner
              ? const Center(child: CircularProgressIndicator())
              : RefreshIndicator(
                  onRefresh: () => appState.fetchWallet(),
                  child: SingleChildScrollView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.all(25),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (appState.walletError != null) ...[
                          Container(
                            width: double.infinity,
                            margin: const EdgeInsets.only(bottom: 16),
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: Colors.redAccent.withValues(alpha: 0.15),
                              borderRadius: BorderRadius.circular(12),
                              border: Border.all(color: Colors.redAccent.withValues(alpha: 0.4)),
                            ),
                            child: Row(
                              children: [
                                const Icon(Icons.error_outline, color: Colors.redAccent),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Text(
                                    appState.walletError!,
                                    style: GoogleFonts.poppins(fontSize: 13, color: Colors.redAccent),
                                  ),
                                ),
                                TextButton(
                                  onPressed: () => appState.fetchWallet(),
                                  child: const Text('Reintentar'),
                                ),
                              ],
                            ),
                          ),
                        ],
                        _buildBalanceCard(appState.totalEquity, appState.balance),
                        const SizedBox(height: 30),
                        Text(
                          "Mi Portafolio",
                          style: GoogleFonts.poppins(
                            fontSize: 18,
                            fontWeight: FontWeight.bold,
                            color: Colors.lightBlueAccent,
                          ),
                        ),
                        const SizedBox(height: 15),
                        _buildPortfolioList(appState),
                      ],
                    ),
                  ),
                ),
        );
      },
    );
  }

  Widget _buildBalanceCard(double totalEquity, double balance) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(25),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFF0D47A1), Color(0xFF00BFFF)],
        ),
        borderRadius: BorderRadius.circular(25),
        boxShadow: [BoxShadow(color: Colors.lightBlueAccent.withAlpha(51), blurRadius: 15, offset: const Offset(0, 10))],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text("Patrimonio Total", style: GoogleFonts.poppins(color: Colors.white70, fontSize: 14)),
          Text(
            "\$${totalEquity.toStringAsFixed(2)}",
            style: GoogleFonts.poppins(color: Colors.white, fontSize: 32, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 15),
          Divider(color: Colors.white.withAlpha(51)),
          const SizedBox(height: 10),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text("Saldo en Efectivo", style: GoogleFonts.poppins(color: Colors.white70, fontSize: 12)),
                  Text(
                    "\$${balance.toStringAsFixed(2)}",
                    style: GoogleFonts.poppins(color: Colors.white, fontSize: 18, fontWeight: FontWeight.bold),
                  ),
                ],
              ),
              ElevatedButton(
                onPressed: _showDepositDialog,
                style: ElevatedButton.styleFrom(
                  backgroundColor: Colors.white.withAlpha(51),
                  foregroundColor: Colors.white,
                  elevation: 0,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                ),
                child: const Text("Depositar"),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildPortfolioList(AppState appState) {
    final activeAssets = appState.portfolioDetails.where((asset) {
      final int qty = (asset['quantity'] as num?)?.toInt() ?? 0;
      return qty > 0;
    }).toList();

    if (activeAssets.isEmpty) {
      return Container(
        padding: const EdgeInsets.all(20),
        child: const Center(
          child: Text(
            "No tienes acciones en posesión.",
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.grey),
          ),
        ),
      );
    }

    return Column(
      children: activeAssets.map<Widget>((asset) {
        final String ticker = (asset['ticker'] ?? '').toString();
        final int quantity = (asset['quantity'] as num?)?.toInt() ?? 0;
        final double avgPrice = (asset['average_price'] as num?)?.toDouble() ?? 0.0;
        final double pnlPct = (asset['pnl_pct'] as num?)?.toDouble() ?? 0.0;
        final double pnlAbs = (asset['pnl_abs'] as num?)?.toDouble() ?? 0.0;

        final bool isUp = pnlAbs >= 0;
        final Color pnlColor = isUp ? Colors.greenAccent : Colors.redAccent;

        return GestureDetector(
          onTap: () async {
            await Navigator.push(
              context,
              MaterialPageRoute(builder: (context) => StockDetailScreen(ticker: ticker)),
            );
            if (mounted) {
              appState.fetchWallet();
            }
          },
          child: Container(
            margin: const EdgeInsets.only(bottom: 15),
            padding: const EdgeInsets.all(15),
            decoration: BoxDecoration(
              color: Theme.of(context).cardColor,
              borderRadius: BorderRadius.circular(20),
              border: Border.all(color: Theme.of(context).dividerColor.withAlpha(26)),
              boxShadow: [BoxShadow(color: Colors.black.withAlpha(13), blurRadius: 10)],
            ),
            child: Column(
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Row(
                      children: [
                        CircleAvatar(
                          backgroundColor: Colors.lightBlueAccent.withAlpha(26),
                          child: Text(
                            ticker.isNotEmpty ? ticker[0] : '?',
                            style: const TextStyle(fontWeight: FontWeight.bold, color: Colors.lightBlueAccent),
                          ),
                        ),
                        const SizedBox(width: 15),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              ticker,
                              style: GoogleFonts.poppins(
                                fontWeight: FontWeight.bold,
                                fontSize: 16,
                                color: Theme.of(context).textTheme.bodyLarge?.color,
                              ),
                            ),
                            Text("$quantity acciones", style: GoogleFonts.poppins(color: Colors.grey, fontSize: 13)),
                          ],
                        ),
                      ],
                    ),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Text(
                          "${isUp ? '+' : ''}${pnlPct.toStringAsFixed(2)}%",
                          style: GoogleFonts.poppins(fontWeight: FontWeight.bold, fontSize: 15, color: pnlColor),
                        ),
                        Text(
                          "${isUp ? '+' : ''}\$${pnlAbs.toStringAsFixed(2)}",
                          style: GoogleFonts.poppins(fontSize: 12, color: pnlColor.withAlpha(204)),
                        ),
                      ],
                    ),
                  ],
                ),
                const SizedBox(height: 15),
                Divider(color: Theme.of(context).dividerColor.withAlpha(26), height: 1),
                const SizedBox(height: 10),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      "P. Promedio: \$${avgPrice.toStringAsFixed(2)}",
                      style: GoogleFonts.poppins(color: Colors.grey[500], fontSize: 12),
                    ),
                    GestureDetector(
                      onTap: () => _showSellDialog(ticker, quantity),
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 8),
                        decoration: BoxDecoration(
                          color: Colors.redAccent.withAlpha(26),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: const Text(
                          "Vender",
                          style: TextStyle(color: Colors.redAccent, fontSize: 12, fontWeight: FontWeight.bold),
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        );
      }).toList(),
    );
  }
}
