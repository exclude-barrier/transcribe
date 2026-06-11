r"""
Lokale Transkription mit Sprecher-Erkennung (Resemblyzer-Variante)
==================================================================
whisperX (large-v3, GPU) fuer Transkription + Diarization
Resemblyzer fuer das Wiedererkennen bekannter Sprecher (Enrollment)

ALLES LOKAL. Kein AccessKey, kein SpeechBrain-Modul-Ballast (kein k2/nlp).

-----------------------------------------------------------------------------
INSTALLATION
-----------------------------------------------------------------------------
    Empfohlen: install.ps1 ausfuehren (Rechtsklick -> "Mit PowerShell
    ausfuehren"). Das prueft Voraussetzungen, legt ein venv an, installiert
    alle Pakete und fragt den HuggingFace-Token ab. Danach: start.bat.

    Manuell (alternativ, Python 3.10-3.13):
        python -m venv venv
        .\venv\Scripts\Activate.ps1
        pip install torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu126
        pip install -r requirements.txt
        pip install webrtcvad-wheels
        pip install resemblyzer --no-deps

HF-Token: wird aus der Datei hf_token.txt (neben diesem Skript) oder aus der
Umgebungsvariable HF_TOKEN gelesen.

STARTEN:
    start.bat  (Doppelklick)   oder:   python sprecher_transkript_resemblyzer.py
    -> http://127.0.0.1:7860

-----------------------------------------------------------------------------
ABLAUF
-----------------------------------------------------------------------------
TAB 1 "Sprecher anlernen":
    Name + Audiomaterial pro Person. Embedding wird berechnet und in
    ./sprecher_profile_rsmblzr/<Name>.npy gespeichert.

TAB 2 "Transkribieren":
    Aufnahme waehlen. whisperX transkribiert + trennt, Resemblyzer ordnet
    je Abschnitt den aehnlichsten angelernten Sprecher zu.

-----------------------------------------------------------------------------
SCHWELLWERT
-----------------------------------------------------------------------------
Resemblyzer-Cosine-Werte liegen typischerweise hoeher als bei ECAPA.
Startwert 0.65. Zu viele "Unbekannt" -> senken. Falsche Zuordnungen -> erhoehen.
Per Slider in der GUI justierbar.

HINWEIS: Resemblyzer nutzt ein eigenes Embedding-Format. Profile aus der
SpeechBrain-Variante sind NICHT kompatibel -> Sprecher hier neu anlernen.
"""

import os
import tempfile
import subprocess
import shutil
from pathlib import Path

import numpy as np
import soundfile as sf
import gradio as gr

# ----------------------------------------------------------------------------
# Konfiguration
# ----------------------------------------------------------------------------
PROFILE_DIR = Path(__file__).parent / "sprecher_profile_rsmblzr"
PROFILE_DIR.mkdir(exist_ok=True)

SAMPLE_RATE = 16000
WHISPER_MODEL = "large-v3"       # auf GPU: beste Qualitaet
WHISPER_MODEL_CPU = "small"      # auf CPU: kleineres Modell, sonst unbrauchbar langsam
SIM_THRESHOLD = 0.65

_state = {"encoder": None, "whisper_model": None, "device": None}


def _get_device():
    """'cuda' wenn NVIDIA-GPU verfuegbar, sonst 'cpu' (langsam)."""
    if _state["device"] is None:
        import torch
        _state["device"] = "cuda" if torch.cuda.is_available() else "cpu"
    return _state["device"]


# ----------------------------------------------------------------------------
# Audio-Hilfen
# ----------------------------------------------------------------------------
def _to_wav_16k_mono(src_path):
    """Beliebiges Audio -> 16kHz/mono WAV (Pfad zur Temp-Datei)."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError(
            "ffmpeg nicht gefunden. 'winget install Gyan.FFmpeg', "
            "PowerShell neu starten."
        )
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src_path),
         "-ac", "1", "-ar", str(SAMPLE_RATE), tmp.name],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg-Fehler:\n{res.stderr[-600:]}")
    return tmp.name


def _get_encoder():
    """Resemblyzer VoiceEncoder laden (einmalig, GPU wenn moeglich)."""
    if _state["encoder"] is None:
        from resemblyzer import VoiceEncoder
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _state["encoder"] = VoiceEncoder(device=device)
    return _state["encoder"]


def _embed_signal(signal_f32):
    """float32-Audio (16k mono) -> 256-dim Embedding (numpy, L2-normiert)."""
    from resemblyzer import preprocess_wav
    enc = _get_encoder()
    # Resemblyzer erwartet vorverarbeitetes Audio (VAD/Normalisierung)
    wav = preprocess_wav(signal_f32, source_sr=SAMPLE_RATE)
    emb = enc.embed_utterance(wav)
    return emb / (np.linalg.norm(emb) + 1e-9)


def _embed_file(path):
    """Audiodatei -> Embedding."""
    wav_path = _to_wav_16k_mono(path)
    try:
        signal, _ = sf.read(wav_path, dtype="float32")
    finally:
        os.unlink(wav_path)
    return _embed_signal(signal)


# ----------------------------------------------------------------------------
# TAB 1: Enrollment
# ----------------------------------------------------------------------------
def enroll_speaker(name, audio_files, progress=gr.Progress()):
    if not name or not name.strip():
        return "FEHLER: Bitte einen Namen eingeben.", _profile_list()
    if not audio_files:
        return "FEHLER: Bitte mindestens eine Audiodatei hochladen.", _profile_list()

    name = name.strip()
    try:
        embs = []
        for i, af in enumerate(audio_files):
            progress(i / max(len(audio_files), 1),
                     desc=f"Verarbeite Datei {i+1}/{len(audio_files)}")
            embs.append(_embed_file(af))
        profile = np.mean(np.stack(embs), axis=0)
        profile = profile / (np.linalg.norm(profile) + 1e-9)
        np.save(PROFILE_DIR / f"{name}.npy", profile)
        return (f"'{name}' angelernt aus {len(embs)} Datei(en). "
                f"Profil gespeichert."), _profile_list()
    except Exception as e:
        return f"FEHLER: {e}", _profile_list()


def _profile_list():
    profs = sorted(p.stem for p in PROFILE_DIR.glob("*.npy"))
    if not profs:
        return "Noch keine Profile angelernt."
    return "Angelernte Sprecher:\n- " + "\n- ".join(profs)


def delete_profile(name):
    if not name or not name.strip():
        return "Bitte Namen des zu loeschenden Profils eingeben.", _profile_list()
    target = PROFILE_DIR / f"{name.strip()}.npy"
    if target.exists():
        target.unlink()
        return f"Profil '{name.strip()}' geloescht.", _profile_list()
    return f"Kein Profil namens '{name.strip()}' gefunden.", _profile_list()


# ----------------------------------------------------------------------------
# TAB 2: Transkription + Zuordnung
# ----------------------------------------------------------------------------
def _load_whisper():
    import whisperx
    if _state["whisper_model"] is None:
        device = _get_device()
        # GPU: grosses Modell + float16. CPU: kleineres Modell + int8,
        # sonst dauert die Transkription unbrauchbar lange.
        model_name = WHISPER_MODEL if device == "cuda" else WHISPER_MODEL_CPU
        compute_type = "float16" if device == "cuda" else "int8"
        _state["whisper_model"] = whisperx.load_model(
            model_name, device=device, compute_type=compute_type, language="de"
        )
    return whisperx


def _load_profiles():
    names, vecs = [], []
    for p in sorted(PROFILE_DIR.glob("*.npy")):
        names.append(p.stem)
        vecs.append(np.load(p))
    return names, vecs


def _get_hf_token():
    """HF-Token: erst Umgebungsvariable, dann hf_token.txt neben dem Skript."""
    tok = os.environ.get("HF_TOKEN", "").strip()
    if tok:
        return tok
    tok_file = Path(__file__).parent / "hf_token.txt"
    if tok_file.exists():
        return tok_file.read_text(encoding="utf-8").strip()
    return None


def transcribe(audio, threshold, progress=gr.Progress()):
    if not audio:
        return "FEHLER: Keine Aufnahme ausgewaehlt.", None

    hf_token = _get_hf_token()
    if not hf_token:
        return ("FEHLER: Kein HuggingFace-Token. Entweder hf_token.txt anlegen "
                "oder $env:HF_TOKEN setzen. Siehe README."), None

    # Ohne angelernte Profile laeuft die Transkription trotzdem -
    # Sprecher werden dann generisch nummeriert (Sprecher 1, 2, ...).
    names, profiles = _load_profiles()

    try:
        device = _get_device()

        # 1) whisperX: Transkription
        progress(0.1, desc="whisperX laedt / transkribiert")
        whisperx = _load_whisper()
        audio_data = whisperx.load_audio(audio)
        batch_size = 16 if device == "cuda" else 4
        result = _state["whisper_model"].transcribe(audio_data, batch_size=batch_size)

        # 2) Alignment
        progress(0.4, desc="Alignment")
        align_model, meta = whisperx.load_align_model(
            language_code="de", device=device)
        result = whisperx.align(result["segments"], align_model, meta,
                                audio_data, device)

        # 3) Diarization
        progress(0.55, desc="Diarization")
        diarize_model = whisperx.diarize.DiarizationPipeline(
            token=hf_token, device=device)
        diarize_segments = diarize_model(audio_data)
        result = whisperx.assign_word_speakers(diarize_segments, result)

        # 4) Ganzes Audio als 16k mono float32
        progress(0.7, desc="Sprecher-Embeddings berechnen")
        wav_path = _to_wav_16k_mono(audio)
        full_signal, _ = sf.read(wav_path, dtype="float32")
        os.unlink(wav_path)

        profile_mat = np.stack(profiles) if profiles else None  # (n_speakers, 256)
        generic = {}  # Diarization-Label -> "Sprecher N" (falls keine Profile)

        # 5) Pro Segment: Embedding -> aehnlichsten Sprecher
        progress(0.85, desc="Zuordnung")
        lines = []
        for seg in result["segments"]:
            s_start = float(seg.get("start", 0))
            s_end = float(seg.get("end", s_start))
            a = int(s_start * SAMPLE_RATE)
            b = int(s_end * SAMPLE_RATE)
            chunk = full_signal[a:b]

            spk_label = seg.get("speaker", "?")
            if profile_mat is None:
                speaker = generic.setdefault(
                    spk_label, f"Sprecher {len(generic) + 1}")
            else:
                speaker = f"Unbekannt ({spk_label})"
                if len(chunk) >= SAMPLE_RATE:   # mind. 1s fuer stabiles Embedding
                    try:
                        emb = _embed_signal(chunk)
                        sims = profile_mat @ emb
                        best = int(np.argmax(sims))
                        if float(sims[best]) >= threshold:
                            speaker = names[best]
                    except Exception:
                        pass  # zu kurzes/leises Segment -> Unbekannt
            lines.append(f"{speaker}: {seg.get('text', '').strip()}")

        transcript = "\n".join(lines)
        out_path = Path(audio).with_name(Path(audio).stem + "_transkript.txt")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(transcript)

        progress(1.0, desc="Fertig")
        return transcript, str(out_path)

    except Exception as e:
        return f"FEHLER: {e}", None


# ----------------------------------------------------------------------------
# Oberflaeche
# ----------------------------------------------------------------------------
with gr.Blocks(title="Lokale Transkription + Sprecher-Erkennung") as demo:
    gr.Markdown(
        "# Lokale Transkription mit Sprecher-Erkennung\n"
        "whisperX (GPU) + Resemblyzer. **Alles lokal, Open Source, "
        "nichts wird hochgeladen.**"
    )

    with gr.Tab("Sprecher anlernen"):
        gr.Markdown(
            "Pro Person einmalig anlernen. Je mehr saubere Sprache (nur diese "
            "Person, am besten mehrere Dateien), desto robuster. "
            "Profile bleiben gespeichert."
        )
        en_name = gr.Textbox(label="Name", placeholder="z.B. Person A")
        en_audio = gr.File(
            label="Audiomaterial (eine oder mehrere Dateien)",
            file_count="multiple", file_types=["audio"])
        en_btn = gr.Button("Anlernen", variant="primary")
        en_status = gr.Textbox(label="Status", lines=3)
        en_list = gr.Textbox(label="Vorhandene Profile",
                             value=_profile_list(), lines=6)

        gr.Markdown("---\n**Profil loeschen** (Name eingeben):")
        del_name = gr.Textbox(label="Profilname", placeholder="z.B. Person A")
        del_btn = gr.Button("Profil loeschen")

        en_btn.click(enroll_speaker, [en_name, en_audio], [en_status, en_list])
        del_btn.click(delete_profile, [del_name], [en_status, en_list])

    with gr.Tab("Transkribieren"):
        gr.Markdown(
            "Aufnahme waehlen. whisperX transkribiert + trennt die Sprecher, "
            "Resemblyzer ordnet die angelernten Namen zu. Ohne angelernte "
            "Profile heissen die Sprecher generisch 'Sprecher 1', 'Sprecher 2', ..."
        )
        tr_audio = gr.Audio(label="Aufnahme", type="filepath")
        tr_thresh = gr.Slider(
            0.0, 1.0, value=SIM_THRESHOLD, step=0.01,
            label="Erkennungs-Schwelle (hoeher = strenger, mehr 'Unbekannt')")
        tr_btn = gr.Button("Transkribieren", variant="primary")
        tr_out = gr.Textbox(label="Transkript", lines=22)
        tr_file = gr.File(label="Gespeicherte Datei")
        tr_btn.click(transcribe, [tr_audio, tr_thresh], [tr_out, tr_file])

if __name__ == "__main__":
    dev = _get_device()
    if dev == "cuda":
        print(f"[OK] NVIDIA-GPU erkannt - laeuft auf der GPU (Modell: {WHISPER_MODEL}).")
    else:
        print(f"[!] Keine NVIDIA-GPU erkannt - laeuft auf der CPU (Modell: "
              f"{WHISPER_MODEL_CPU} statt {WHISPER_MODEL}). Funktioniert, ist "
              f"aber langsamer und etwas ungenauer als auf der GPU.")
    demo.launch(inbrowser=True)
