/// Conservative Russian-only sentence chunking for the experimental
/// Silero v5_5_ru voice path. Pure Dart: safe to regression-test without JNI.
class DreamSpeechChunks {
  const DreamSpeechChunks._();

  static const maxCharacters = 130;
  static const maxChunks = 48;

  static const digits = <String>[
    'ноль', 'один', 'два', 'три', 'четыре',
    'пять', 'шесть', 'семь', 'восемь', 'девять',
  ];

  static List<String> split(String source) {
    if (source.trim().isEmpty) return const <String>[];

    final spokenDigits = source.toLowerCase().replaceAllMapped(
      RegExp(r'[0-9]'),
      (match) => ' ${digits[int.parse(match.group(0)!)]} ',
    );
    final russianOnly = spokenDigits
        .replaceAll(RegExp(r'[^а-яё\\s.,!?;:+\\-–…]'), ' ')
        .replaceAll(RegExp(r'\\s+'), ' ')
        .trim();

    if (!RegExp(r'[а-яё]').hasMatch(russianOnly)) {
      // Never send a punctuation-only or unsupported Latin response to TTS.
      return const <String>[];
    }

    final output = <String>[];
    var buffer = '';
    final tokens = russianOnly.split(' ');

    void flush() {
      final part = buffer.trim();
      if (part.isNotEmpty && RegExp(r'[а-яё]').hasMatch(part)) {
        if (output.length >= maxChunks) {
          throw StateError('Ответ слишком длинный для экспериментального TTS');
        }
        output.add(part);
      }
      buffer = '';
    }

    for (final token in tokens) {
      if (token.isEmpty) continue;
      if (token.length > maxCharacters) {
        flush();
        for (var at = 0; at < token.length; at += maxCharacters) {
          final end = (at + maxCharacters < token.length)
              ? at + maxCharacters
              : token.length;
          buffer = token.substring(at, end);
          flush();
        }
        continue;
      }
      final newSize = buffer.isEmpty ? token.length : buffer.length + token.length + 1;
      if (newSize > maxCharacters) flush();
      buffer = buffer.isEmpty ? token : '$buffer $token';
      if (RegExp(r'[.!?…]$').hasMatch(token)) flush();
    }
    flush();
    return output;
  }
}
