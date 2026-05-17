import chromadb


client = chromadb.PersistentClient(
    path="./chroma_db"
)


collection = client.get_or_create_collection(
    name="engineering_memory"
)



def save_architecture(text):

    collection.add(
        documents=[text],
        ids=[str(hash(text))]
    )



def retrieve_context(query):

    result = collection.query(
        query_texts=[query],
        n_results=2
    )

    docs = (result.get(
        "documents"
    ) or [[]])[0] or []

    return "\n".join(docs)