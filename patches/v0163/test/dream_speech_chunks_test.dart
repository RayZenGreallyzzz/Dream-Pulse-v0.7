// ignore_for_file: avoid_relative_lib_imports
import 'package:flutter_test/flutter_test.dart';
import '../lib/voice/dream_speech_chunks.dart';
import '../lib/voice/dream_pulse_voice_backend.dart';

void main() {
  test('Russian replies are chunked without truncating words', () {
    final text = List.filled(
      20, 'Сегодня Dream Pulse внимательно слушает и отвечает.',
    ).join(' ');
    final chunks = DreamSpeechChunks.split(text);
    expect(chunks.length, greaterThan(2));
    expect(chunks.every((chunk) =>
        chunk.length <= DreamSpeechChunks.maxCharacters), isTrue);
    expect(chunks.every((chunk) => chunk.contains('сегодня') ||
        chunk.contains('dream') == false), isTrue);
    expect(chunks.join(' '), contains('внимательно'));
  });

  test('digits become speakable Cyrillic words', () {
    expect(DreamSpeechChunks.split('2026 год.').join(' '),
        'два ноль два шесть год.');
  });

  test('unsupported English and emoji-only messages stay silent', () {
    expect(DreamSpeechChunks.split('HELLO  🤖'), isEmpty);
    expect(DreamSpeechChunks.split(''), isEmpty);
  });

  test('long answers fail visibly rather than silently disappearing', () {
    final long = List.filled(1000, 'привет мир.').join(' ');
    expect(() => DreamSpeechChunks.split(long), throwsStateError);
  });

  test('experimental voice playback is disabled by default', () {
    final backend = DreamPulseVoiceBackend();
    expect(backend.experimentalStyleSpeechEnabled, isFalse);
    expect(backend.ready, isFalse);
  });
}
