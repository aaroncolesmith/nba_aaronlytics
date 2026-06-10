import os
import json
import logging
import requests
from typing import Optional, Dict, Any, List

logger = logging.getLogger(__name__)

class AIClient:
    def __init__(self, backend: str = "ollama", model: str = "qwen2.5:7b", api_key: Optional[str] = None):
        self.backend = backend.lower()
        self.model = model
        self.api_key = api_key or os.environ.get("GOOGLE_API_KEY") or os.environ.get("NVIDIA_API_KEY")

    def query(self, prompt: str, system_prompt: str = "You are an expert NBA data analyst.") -> str:
        """
        Generic query to the LLM backend.
        """
        if self.backend == "ollama":
            return self._call_ollama(prompt, system_prompt)
        elif self.backend == "gemini":
            return self._call_gemini(prompt, system_prompt)
        elif self.backend == "nvidia":
            return self._call_nvidia(prompt, system_prompt)
        else:
            raise ValueError(f"Unsupported AI backend: {self.backend}")

    def _call_ollama(self, prompt: str, system_prompt: str):
        try:
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt}
                ],
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    "num_predict": 2048
                }
            }
            response = requests.post("http://localhost:11434/api/chat", json=payload, timeout=600)
            response.raise_for_status()
            return response.json()['message']['content']
        except Exception as e:
            logger.error(f"Ollama Error: {e}")
            return f"Error connecting to Ollama: {str(e)}"

    def _call_gemini(self, prompt: str, system_prompt: str):
        api_key = self.api_key or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            return "Error: GOOGLE_API_KEY not found."

        full_prompt = f"{system_prompt}\n\n{prompt}"

        # Try new google-genai SDK first (v1.x)
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model=self.model,
                contents=full_prompt,
            )
            return response.text
        except ImportError:
            pass  # fall through to legacy SDK
        except Exception as e:
            logger.error(f"Gemini (google-genai) Error: {e}")
            return f"Gemini Error: {str(e)}"

        # Fallback: legacy google-generativeai SDK
        try:
            import google.generativeai as genai_legacy
            genai_legacy.configure(api_key=api_key)
            model = genai_legacy.GenerativeModel(self.model)
            response = model.generate_content(full_prompt)
            return response.text
        except ImportError:
            return "Error: neither google-genai nor google-generativeai package is installed."
        except Exception as e:
            logger.error(f"Gemini (legacy) Error: {e}")
            return f"Gemini Error: {str(e)}"


    def _call_nvidia(self, prompt: str, system_prompt: str):
        api_key = self.api_key or os.environ.get("NVIDIA_API_KEY")
        if not api_key:
            return "Error: NVIDIA_API_KEY not found."
            
        invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "max_tokens": 2048,
            "temperature": 0.20,
            "top_p": 1.00,
            "stream": False
        }
        try:
            response = requests.post(invoke_url, headers=headers, json=payload, timeout=600)
            response.raise_for_status()
            return response.json()['choices'][0]['message']['content']
        except Exception as e:
            logger.error(f"NVIDIA Error: {e}")
            return f"NVIDIA Error: {str(e)}"
