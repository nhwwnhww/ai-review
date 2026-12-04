export const DEFAULT_LLM_MODEL = "qwen3.5:4b";

export type LLMProvider = "ollama" | "gemini" | "openai";

export interface LLMModelOption {
  label: string;
  value: string;
  provider: LLMProvider;
}

export const LLM_MODELS: LLMModelOption[] = [
  { label: "Qwen 3.5 4B (Ollama)", value: DEFAULT_LLM_MODEL, provider: "ollama" },
  { label: "Qwen 3.5 9B (Ollama)", value: "qwen3.5:9b", provider: "ollama" },
  { label: "Qwen 2.5 3B Instruct (Ollama)", value: "qwen2.5:3b-instruct", provider: "ollama" },
  { label: "Qwen 2.5 7B Instruct (Ollama)", value: "qwen2.5:7b-instruct", provider: "ollama" },
  { label: "Gemini 3.5 Flash-Lite (Google AI)", value: "gemini-3.5-flash-lite", provider: "gemini" },
  { label: "Gemini 3.8 Flash (Google AI)", value: "gemini-3.8-flash", provider: "gemini" },
  { label: "Gemini 4 Hydrogen (Google AI)", value: "gemini-4-hydrogen", provider: "gemini" },
  { label: "Gemini 4 Neon (Google AI)", value: "gemini-4-neon", provider: "gemini" },
  { label: "Gemini 4 Carbon (Google AI)", value: "gemini-4-carbon", provider: "gemini" },
  { label: "GPT-4o", value: "gpt-4o", provider: "openai" },
];
