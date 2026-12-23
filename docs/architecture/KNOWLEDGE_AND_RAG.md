# Document Processing and Grounded Retrieval

[Architecture](SYSTEM_OVERVIEW.md) · [Privacy rules](../security/PRIVACY_AND_ACCESS_CONTROL.md)

1. Read approved Google Docs and PDF files from the Drive folder. Record extraction failures for review.
2. Split the text into short passages and retain the document title, ID, and page or passage location where available.
3. Retrieve relevant passages from the search index. Display source names and links where access is available. Remove documents from search after processing their removal from the source folder.
4. Begin with PostgreSQL text search. Evaluate equivalent queries in Modern Standard Arabic, Jordanian Arabic, and English. If results are insufficient, evaluate semantic search, which uses numeric text representations called embeddings to rank passages by meaning.
5. Compose the answer from sufficient evidence. If an external model is used, send a generalized question and cleared excerpts under the privacy rules. The server assembles citations from the retrieved sources.
6. If evidence is insufficient, say so and show the school phone number. Use the structured Classroom path for published lessons and assignments.

The embedding model, language model provider, and retrieval thresholds are open pending evaluation.
