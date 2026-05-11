"""Audio generation for video ads."""

import numpy as np
from pathlib import Path
from loguru import logger

from src.utils.config import Config


class AudioGenerator:
    """Generates background music and sound effects."""

    def __init__(self, config: Config):
        self.config = config
        self.duration = config.duration
        self.sample_rate = 44100

    def generate(self, output_path: Path) -> str:
        """Generate audio track.

        Args:
            output_path: Output audio file path

        Returns:
            Path to generated audio
        """
        if self.config.music_file:
            return self._use_custom_music(output_path)

        logger.info(f"Generating {self.config.music} audio track")

        if self.config.music == "upbeat":
            audio = self._generate_upbeat()
        elif self.config.music == "calm":
            audio = self._generate_calm()
        elif self.config.music == "epic":
            audio = self._generate_epic()
        elif self.config.music == "corporate":
            audio = self._generate_corporate()
        else:
            audio = self._generate_silence()

        # Save
        self._save_audio(audio, output_path)

        logger.info(f"Audio saved: {output_path}")
        return str(output_path)

    def _generate_upbeat(self) -> np.ndarray:
        """Generate upbeat electronic music."""
        t = np.linspace(0, self.duration, int(self.sample_rate * self.duration))
        audio = np.zeros_like(t)

        # Simple drum pattern
        bpm = 128
        beat_interval = 60 / bpm

        for beat_time in np.arange(0, self.duration, beat_interval):
            beat_sample = int(beat_time * self.sample_rate)
            if beat_sample < len(audio):
                # Kick drum
                kick = self._kick_drum(t[:1000])
                end = min(beat_sample + len(kick), len(audio))
                audio[beat_sample:end] += kick[:end-beat_sample] * 0.5

        # Add bassline
        bass_freq = 80
        bass = np.sin(2 * np.pi * bass_freq * t) * 0.3
        bass *= (np.sin(2 * np.pi * t * bpm / 60) > 0).astype(float)
        audio += bass

        # Add melody
        melody_freq = 440
        melody = np.sin(2 * np.pi * melody_freq * t) * 0.1
        melody *= np.sin(2 * np.pi * t * 2)  # Tremolo
        audio += melody

        return audio

    def _generate_calm(self) -> np.ndarray:
        """Generate calm ambient music."""
        t = np.linspace(0, self.duration, int(self.sample_rate * self.duration))
        audio = np.zeros_like(t)

        # Ambient pads
        freqs = [220, 330, 440]
        for freq in freqs:
            wave = np.sin(2 * np.pi * freq * t) * 0.1
            wave *= np.sin(2 * np.pi * t * 0.5) * 0.5 + 0.5  # Slow fade
            audio += wave

        return audio

    def _generate_epic(self) -> np.ndarray:
        """Generate epic orchestral-style music."""
        t = np.linspace(0, self.duration, int(self.sample_rate * self.duration))
        audio = np.zeros_like(t)

        # Dramatic low frequencies
        for freq in [55, 110, 165]:
            wave = np.sin(2 * np.pi * freq * t) * 0.15
            audio += wave

        # Rising intensity
        intensity = np.linspace(0.3, 1.0, len(t))
        audio *= intensity

        return audio

    def _generate_corporate(self) -> np.ndarray:
        """Generate corporate-style music."""
        t = np.linspace(0, self.duration, int(self.sample_rate * self.duration))
        audio = np.zeros_like(t)

        # Clean, professional sound
        bpm = 100
        for freq in [330, 440, 550]:
            wave = np.sin(2 * np.pi * freq * t) * 0.1
            audio += wave

        return audio

    def _generate_silence(self) -> np.ndarray:
        """Generate silence."""
        return np.zeros(int(self.sample_rate * self.duration))

    def _kick_drum(self, t_short):
        """Generate kick drum sound."""
        freq = 60
        decay = np.exp(-t_short * 20)
        return np.sin(2 * np.pi * freq * t_short) * decay

    def _save_audio(self, audio: np.ndarray, output_path: Path):
        """Save audio to file."""
        # Normalize
        max_val = np.max(np.abs(audio))
        if max_val > 0:
            audio = audio / max_val * 0.9

        # Convert to 16-bit
        audio_int16 = (audio * 32767).astype(np.int16)

        try:
            import soundfile as sf
            sf.write(str(output_path), audio_int16, self.sample_rate)
        except ImportError:
            # Fallback to scipy
            from scipy.io import wavfile
            wavfile.write(str(output_path), self.sample_rate, audio_int16)

    def _use_custom_music(self, output_path: Path) -> str:
        """Use custom music file."""
        import shutil
        shutil.copy(self.config.music_file, output_path)
        return str(output_path)
