import numpy as np

from hybrid_qa_service.retrieval.vector_processor import VectorProcessor


def test_vector_processor_whitening_and_normalization():
    processor = VectorProcessor("non-existent-model", whitening_dim=4, normalize_vectors=True)
    raw_vectors = np.array(
        [
            [1.0, 2.0, 3.0, 4.0],
            [2.0, 3.0, 4.0, 5.0],
            [3.0, 4.0, 5.0, 6.0],
            [4.0, 5.0, 6.0, 7.0],
        ],
        dtype=np.float32,
    )
    processor.fit_whitening(raw_vectors)
    encoded = processor.encode_documents(["重置 密码", "升级 ota"])
    assert encoded.shape[0] == 2
    assert encoded.shape[1] >= 4
    norms = np.linalg.norm(encoded, axis=1)
    assert np.allclose(norms, np.ones_like(norms), atol=1e-5)
