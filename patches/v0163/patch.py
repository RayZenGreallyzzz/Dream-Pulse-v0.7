"""v0.16.3: opt-in conversational Silero + trained timbre speech.

All custom voice timbres are experimental, based on a stock female Silero
speaker. No claims of speaker cloning; Irina intentionally not substituted.
No modification to Dream Pulse Core or the existing API/LLM components.
"""
from pathlib import Path
import shutil


def once(file, old, new):
    p = Path(file)
    code = p.read_text(encoding="utf-8")
    count = code.count(old)
    if count != 1:
        raise RuntimeError(f"{file}: expected one anchor, found {count}: {old[:85]!r}")
    p.write_text(code.replace(old, new, 1), encoding="utf-8")


def between(file, begin, end, replacement):
    p = Path(file)
    code = p.read_text(encoding="utf-8")
    a = code.find(begin)
    b = code.find(end, a + len(begin))
    if a < 0 or b < 0 or a >= b or code.count(begin) != 1:
        raise RuntimeError(f"{file}: voice backend method boundaries changed")
    p.write_text(code[:a] + replacement + code[b:], encoding="utf-8")


def main():
    once("pubspec.yaml", "version: 0.16.2+46", "version: 0.16.3+47")
    shutil.copyfile(
        "patches/v0163/lib/voice/dream_speech_chunks.dart",
        "lib/voice/dream_speech_chunks.dart",
    )
    shutil.copyfile(
        "patches/v0163/test/dream_speech_chunks_test.dart",
        "test/dream_speech_chunks_test.dart",
    )

    # The previous regression assumed the engine could never speak.
    # With opt-in support the correct invariant is: no model/permission
    # means no synthesis, and a visible explanation instead of silence.
    once(
        "test/voice_catalog_test.dart",
        "expect(backend.status, contains('синтез ещё не подключён'));",
        "expect(backend.status, contains('Озвучка недоступна'));",
    )

    backend = "lib/voice/dream_pulse_voice_backend.dart"
    once(
        backend,
        "import 'package:flutter/services.dart';",
        "import 'package:flutter/services.dart';\n"
        "import 'dream_speech_chunks.dart';",
    )
    once(
        backend,
        "  static const _voiceKey = 'dream_pulse_tts_selected_voice';\n",
        """  static const _voiceKey = 'dream_pulse_tts_selected_voice';
  static const _optInKey = 'dream_pulse_tts_experimental_speech_opt_in';
  static const _styledVoiceIds = <String>{
    'dream_ref_hello',
    'dream_ref_calm',
    'dream_ref_weather',
    'dream_ref_long',
  };
""",
    )
    once(
        backend,
        "  bool _previewingBase = false;\n",
        """  bool _previewingBase = false;
  bool experimentalStyleSpeechEnabled = false;
  int _speechEpoch = 0;
""",
    )
    once(
        backend,
        "  Future<void> init() async {\n",
        """  void _refreshReady() {
    ready = experimentalStyleSpeechEnabled &&
        basePreviewReady &&
        _styledVoiceIds.contains(profile.voice);
  }

  Future<void> setExperimentalStyleSpeechEnabled(bool enabled) async {
    if (!enabled) await stop();
    experimentalStyleSpeechEnabled = enabled;
    await _storage.write(key: _optInKey, value: enabled ? '1' : '0');
    _refreshReady();
    status = enabled
        ? (ready
            ? 'Экспериментальная озвучка активна: ${label(profile.voice)}'
            : 'Нужны Silero Full Lite ZIP и один из четырёх голосов')
        : 'Экспериментальная озвучка ответов отключена';
  }

  Future<void> init() async {
""",
    )
    once(
        backend,
        "    final stored = await _storage.read(key: _voiceKey);\n",
        """    final stored = await _storage.read(key: _voiceKey);
    experimentalStyleSpeechEnabled =
        (await _storage.read(key: _optInKey)) == '1';
""",
    )
    p = Path(backend)
    code = p.read_text(encoding="utf-8")
    original = "      ready = info['canSynthesize'] == true;\n"
    if code.count(original) != 2:
        raise RuntimeError("Expected two model-status reads before experimental speech")
    p.write_text(code.replace(original, "      _refreshReady();\n"), encoding="utf-8")

    between(
        backend,
        "  Future<void> speak(String text) async {\n",
        "  Future<void> stop() async {\n",
        """  /// Opt-in experimental Russian speech based on a stock Silero speaker
  /// with a fitted spectral filter. NOT a full model of the author's voice.
  Future<void> speak(String text) async {
    if (text.trim().isEmpty) return;
    if (!ready) {
      status = 'Озвучка недоступна: включи экспериментальный режим, '
          'выбери один из четырёх тембров и импортируй Silero Full Lite';
      return;
    }
    final chunks = DreamSpeechChunks.split(text);
    if (chunks.isEmpty) {
      status = 'Нет поддерживаемого русского текста для озвучки';
      return;
    }
    final epoch = ++_speechEpoch;
    speaking = true;
    try {
      for (final chunk in chunks) {
        if (!speaking || epoch != _speechEpoch) return;
        // Reuse the isolated native :silero process and its existing
        // PCM audio path. Each bounded phrase can be interrupted by STOP.
        await _channel.invokeMethod<String>(
          'previewStyle',
          <String, String>{'text': chunk, 'voice': profile.voice},
        ).timeout(const Duration(seconds: 160));
      }
      if (epoch == _speechEpoch) {
        status = 'Экспериментальная озвучка выполнена';
      }
    } catch (error) {
      if (epoch != _speechEpoch) return; // Intentional Stop, not a crash.
      status = 'Ошибка Silero: $error';
      rethrow;
    } finally {
      if (epoch == _speechEpoch) speaking = false;
    }
  }

""",
    )

    once(
        backend,
        """  Future<void> stop() async {
    if (!speaking && !_previewingBase) return;
    speaking = false;""",
        """  Future<void> stop() async {
    ++_speechEpoch;
    if (!speaking && !_previewingBase) return;
    speaking = false;""",
    )
    once(
        backend,
        """    profile = profile.copyWith(voice: id);
    await _storage.write(key: _voiceKey, value: id);
    status = 'Dream Pulse TTS · ${label(id)} · модель готовится';""",
        """    profile = profile.copyWith(voice: id);
    await _storage.write(key: _voiceKey, value: id);
    _refreshReady();
    status = ready
        ? 'Экспериментальный тембр выбран: ${label(id)}'
        : 'Dream Pulse TTS · ${label(id)} · голос ещё не готов';""",
    )

    controller = "lib/avatar/speech_controller.dart"
    once(
        controller,
        """  Future<String> previewSelectedTrainedTimbre() =>
      _local.previewSelectedTimbre();""",
        """  Future<String> previewSelectedTrainedTimbre() =>
      _local.previewSelectedTimbre();

  bool get experimentalStyleSpeechEnabled =>
      _local.experimentalStyleSpeechEnabled;

  Future<void> setExperimentalStyleSpeechEnabled(bool enabled) =>
      _local.setExperimentalStyleSpeechEnabled(enabled);""",
    )

    ui = "lib/ui/assistant_page.dart"
    once(
        ui,
        """                    const Text(
                      'Только экспериментальная обработка тембра. '
                      'Полноценные голоса ещё не дообучены.',""",
        """                    SwitchListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: const Text(
                        'Озвучивать ответы ИИ (экспериментально)',
                      ),
                      subtitle: const Text(
                        'Базовая Baya + обученный тембр, не точный '
                        'авторский голос. Ирина не подменяется.',
                        style: TextStyle(fontSize: 10),
                      ),
                      value: widget.speech.experimentalStyleSpeechEnabled,
                      onChanged: (enabled) async {
                        try {
                          await widget.speech
                              .setExperimentalStyleSpeechEnabled(enabled);
                          if (sheetContext.mounted) {
                            setSheetState(() {
                              voiceNotice = enabled
                                  ? 'Экспериментальный режим включён. '
                                      'Нужны Silero ZIP и один из четырёх '
                                      'авторских тембров.'
                                  : 'Экспериментальный режим выключен.';
                            });
                          }
                        } catch (error) {
                          if (sheetContext.mounted) {
                            setSheetState(() {
                              voiceNotice = 'Режим TTS: $error';
                            });
                          }
                        }
                      },
                    ),
                    const Text(
                      'Только экспериментальная обработка тембра. '
                      'Полноценные голоса ещё не дообучены.',""",
    )


if __name__ == "__main__":
    main()
