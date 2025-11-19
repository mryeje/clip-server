import os
import torch
import gc
import whisperx

# -------------------------------
# Configuration
# -------------------------------
device = "cuda" if torch.cuda.is_available() else "cpu"
compute_type = "float16" if device == "cuda" else "int8"
model_size = "large-v2"
batch_size = 16  # lower if you have VRAM < 8 GB

input_dir = os.getcwd()
output_dir = os.path.join(input_dir, "transcripts")
os.makedirs(output_dir, exist_ok=True)

print(f"🚀 Running WhisperX on {device}")
print(f"📊 Compute precision: {compute_type}")
print(f"📂 Input directory: {input_dir}")
print(f"💾 Output directory: {output_dir}")

# -------------------------------
# Transcription Loop
# -------------------------------
for filename in os.listdir(input_dir):
    if filename.lower().endswith((".mp3", ".wav", ".m4a", ".mp4")):
        audio_path = os.path.join(input_dir, filename)
        base_name = os.path.splitext(filename)[0]
        output_path = os.path.join(output_dir, f"{base_name}_transcript.txt")

        print(f"\n🎙️ Transcribing {filename}...")

        # Load WhisperX model
        model = whisperx.load_model(model_size, device, compute_type=compute_type)
        audio = whisperx.load_audio(audio_path)

        # Step 1: Transcribe
        result = model.transcribe(audio, batch_size=batch_size)
        print(f"✅ Transcription complete ({len(result['segments'])} segments)")

        # Step 2: Alignment
        model_a, metadata = whisperx.load_align_model(language_code=result["language"], device=device)
        aligned_result = whisperx.align(result["segments"], model_a, metadata, audio, device)
        print(f"⏱️ Alignment complete for {filename}")

        # Optional Step 3: Speaker Diarization (requires Hugging Face token)
        # diarize_model = whisperx.DiarizationPipeline(use_auth_token="HF_TOKEN", device=device)
        # diarize_segments = diarize_model(audio)
        # aligned_result = whisperx.assign_word_speakers(diarize_segments, aligned_result)

        # Step 4: Save text output
        with open(output_path, "w", encoding="utf-8") as f:
            for segment in aligned_result["segments"]:
                start = segment.get("start", 0)
                end = segment.get("end", 0)
                text = segment.get("text", "")
                f.write(f"[{start:.2f}s - {end:.2f}s] {text}\n")

        print(f"💾 Saved transcript to {output_path}")

        # Clean up GPU memory
        del model, model_a, metadata
        torch.cuda.empty_cache()
        gc.collect()

print("\n✅ All files processed. Aligned transcripts saved in:", output_dir)
