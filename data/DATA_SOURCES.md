# Curated Apache-2.0 Conversation Data Sources

These are promising general-assistant conversation candidates for JoeBrain. The licenses below are what each Hugging Face dataset card declared when checked on 2026-11-27; re-verify the exact revision and upstream terms before importing. Apache-2.0 metadata alone does not establish the rights for every upstream item in a dataset.

| Dataset | Declared license | Why it may be useful | Important handling |
|---|---|---|---|
| [OpenAssistant/oasst2](https://huggingface.co/datasets/OpenAssistant/oasst2) | Apache-2.0 | Human-generated, human-reviewed assistant conversations. The ready-for-export release contains about 13.9k trees and 135k messages; its flat records include message and parent IDs. Newer OASST release; good first source to evaluate. | Filter to English and preserve each parent chain as context. Trees branch, so select reviewed/high-ranked paths rather than flattening messages into unrelated pairs. |
| [OpenAssistant/oasst1](https://huggingface.co/datasets/OpenAssistant/oasst1) | Apache-2.0 | Earlier human-generated and annotated conversation release, with about 10.4k ready-for-export trees and 88.8k messages. Useful as an alternative or additional source. | Also multilingual and tree-structured. Deduplicate against OASST2 if combining releases; preserve conversation paths and review ratings. |

Both are general-assistant data, not Joe-specific examples. They can provide varied conversational patterns, but should not be treated as approved training data until they pass the repository's normal quality and safety review. See [Training Data Standards](../TRAINING_DATA_STANDARDS.md) for license verification and the required candidate-data pipeline.
