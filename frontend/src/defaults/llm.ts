export const DEFAULT_LLM_MODEL = "qwen3.5:9b";

export const LLM_MODELS = [
  { label: "Qwen 3.5 9B (Ollama)", value: DEFAULT_LLM_MODEL },
  { label: "Qwen 2.5 3B Instruct (Ollama)", value: "qwen2.5:3b-instruct" },
  { label: "Qwen 2.5 7B Instruct (Ollama)", value: "qwen2.5:7b-instruct" },
  { label: "GPT-4o", value: "gpt-4o" },
];
