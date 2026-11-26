class StockModel {
  final String ticker;
  final String nombre;
  double precio;
  double variacion;
  bool colorGreen;
  double volumen;
  double marketCap;
  List<double> history;

  StockModel({
    required this.ticker,
    required this.nombre,
    required this.precio,
    required this.variacion,
    required this.colorGreen,
    required this.volumen,
    required this.marketCap,
    required this.history,
  });

  factory StockModel.fromJson(Map<String, dynamic> json) {
    final double parsedPrice = ((json['precio'] ?? json['price']) as num?)?.toDouble() ?? 0.0;
    final double parsedChange =
        ((json['variacion'] ?? json['change_percent'] ?? json['change']) as num?)?.toDouble() ?? 0.0;
    final dynamic rawColor = json['colorGreen'] ?? json['color_green'];
    final bool parsedColor = rawColor is bool ? rawColor : parsedChange >= 0;

    return StockModel(
      ticker: (json['ticker'] ?? '').toString(),
      nombre: (json['nombre'] ?? json['name'] ?? '').toString(),
      precio: parsedPrice,
      variacion: parsedChange,
      colorGreen: parsedColor,
      volumen: ((json['volumen'] ?? json['volume']) as num?)?.toDouble() ?? 0.0,
      marketCap: ((json['marketCap'] ?? json['market_cap']) as num?)?.toDouble() ?? 0.0,
      history: (json['history'] as List? ?? [])
          .whereType<num>()
          .map((e) => e.toDouble())
          .toList(),
    );
  }

  void updateFromSocket(Map<String, dynamic> data) {
    final num? socketPrice = (data['precio'] ?? data['price']) as num?;
    if (socketPrice != null) {
      precio = socketPrice.toDouble();
    }
    final num? socketChange =
        (data['variacion'] ?? data['change_percent'] ?? data['change']) as num?;
    if (socketChange != null) {
      variacion = socketChange.toDouble();
      colorGreen = variacion >= 0;
    } else if (data['color_green'] is bool) {
      colorGreen = data['color_green'] as bool;
    }
    final num? socketVol = (data['volumen'] ?? data['volume']) as num?;
    if (socketVol != null) {
      volumen = socketVol.toDouble();
    }
  }
}
