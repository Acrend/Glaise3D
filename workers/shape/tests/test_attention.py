"""Sparse attention through PyTorch's kernel, against a naive implementation."""

from __future__ import annotations

import math

import pytest
import torch

from glaise_shape.attention import sparse_attention

HEADS, CHANNELS = 3, 8


class FakeSparse:
    """What the attention reads of TRELLIS.2's SparseTensor: `feats`, `layout`, `replace`."""

    def __init__(self, feats, lengths):
        self.feats = feats
        starts = [sum(lengths[:i]) for i in range(len(lengths))]
        self.layout = [slice(s, s + n) for s, n in zip(starts, lengths, strict=True)]

    def replace(self, feats):
        new = FakeSparse(feats, [])
        new.layout = self.layout
        return new


def naive(q, k, v):
    """softmax(q k^T / sqrt(C)) v for each head of one sequence. [L, H, C] in and out."""
    q, k, v = q.double(), k.double(), v.double()
    out = torch.empty_like(q)
    for head in range(q.shape[1]):
        scores = q[:, head] @ k[:, head].T / math.sqrt(q.shape[2])
        out[:, head] = torch.softmax(scores, dim=-1) @ v[:, head]
    return out


def sequences(feats, layout):
    return [feats[s] for s in layout]


def assert_close(actual, expected):
    assert actual.shape == expected.shape
    assert torch.allclose(actual.double(), expected, atol=1e-5)


LENGTHS = [[7], [5, 9]]  # one sequence, then two of different lengths
IDS = ["one-sequence", "two-sequences"]


@pytest.fixture(autouse=True)
def seeded():
    torch.manual_seed(0)


@pytest.mark.parametrize("lengths", LENGTHS, ids=IDS)
def test_packed_qkv(lengths):
    qkv = FakeSparse(torch.randn(sum(lengths), 3, HEADS, CHANNELS), lengths)
    result = sparse_attention(qkv)
    parts = sequences(qkv.feats, qkv.layout)
    expected = torch.cat([naive(p[:, 0], p[:, 1], p[:, 2]) for p in parts])
    assert_close(result.feats, expected)
    assert result.layout == qkv.layout


@pytest.mark.parametrize("lengths", LENGTHS, ids=IDS)
def test_q_and_packed_kv_with_other_lengths_for_the_keys(lengths):
    kv_lengths = [n + 2 for n in lengths]  # cross attention: the context is longer
    q = FakeSparse(torch.randn(sum(lengths), HEADS, CHANNELS), lengths)
    kv = FakeSparse(torch.randn(sum(kv_lengths), 2, HEADS, CHANNELS), kv_lengths)
    result = sparse_attention(q, kv)
    expected = torch.cat(
        [
            naive(qs, kvs[:, 0], kvs[:, 1])
            for qs, kvs in zip(
                sequences(q.feats, q.layout), sequences(kv.feats, kv.layout), strict=True
            )
        ]
    )
    assert_close(result.feats, expected)
    assert result.layout == q.layout  # the layout of the query


@pytest.mark.parametrize("lengths", LENGTHS, ids=IDS)
def test_separate_q_k_v_given_by_position_or_by_name(lengths):
    kv_lengths = [n + 1 for n in lengths]
    q = FakeSparse(torch.randn(sum(lengths), HEADS, CHANNELS), lengths)
    k = FakeSparse(torch.randn(sum(kv_lengths), HEADS, CHANNELS), kv_lengths)
    v = FakeSparse(torch.randn(sum(kv_lengths), HEADS, CHANNELS), kv_lengths)
    expected = torch.cat(
        [
            naive(*parts)
            for parts in zip(
                sequences(q.feats, q.layout),
                sequences(k.feats, k.layout),
                sequences(v.feats, v.layout),
                strict=True,
            )
        ]
    )
    assert_close(sparse_attention(q, k, v).feats, expected)
    assert_close(sparse_attention(q=q, k=k, v=v).feats, expected)
    assert_close(sparse_attention(q, k=k, v=v).feats, expected)


def test_keyword_arguments_for_the_packed_forms():
    lengths = [4, 6]
    qkv = FakeSparse(torch.randn(10, 3, HEADS, CHANNELS), lengths)
    assert_close(
        sparse_attention(qkv=qkv).feats,
        torch.cat([naive(p[:, 0], p[:, 1], p[:, 2]) for p in sequences(qkv.feats, qkv.layout)]),
    )
    q = FakeSparse(torch.randn(10, HEADS, CHANNELS), lengths)
    kv = FakeSparse(torch.randn(10, 2, HEADS, CHANNELS), lengths)
    positional = sparse_attention(q, kv)
    assert torch.equal(sparse_attention(q=q, kv=kv).feats, positional.feats)


@pytest.mark.parametrize("lengths", LENGTHS, ids=IDS)
def test_a_dense_query_against_sparse_keys_and_values(lengths):
    batch, query_length = len(lengths), 6
    q = torch.randn(batch, query_length, HEADS, CHANNELS)
    kv = FakeSparse(torch.randn(sum(lengths), 2, HEADS, CHANNELS), lengths)
    result = sparse_attention(q, kv)
    assert isinstance(result, torch.Tensor)  # the kind of the query: dense, with a batch axis
    expected = torch.stack(
        [naive(q[i], p[:, 0], p[:, 1]) for i, p in enumerate(sequences(kv.feats, kv.layout))]
    )
    assert_close(result, expected)

    k = FakeSparse(torch.randn(sum(lengths), HEADS, CHANNELS), lengths)
    v = FakeSparse(torch.randn(sum(lengths), HEADS, CHANNELS), lengths)
    result = sparse_attention(q, k, v)
    expected = torch.stack(
        [
            naive(q[i], ks, vs)
            for i, (ks, vs) in enumerate(
                zip(sequences(k.feats, k.layout), sequences(v.feats, v.layout), strict=True)
            )
        ]
    )
    assert_close(result, expected)


def test_sequences_do_not_see_each_other():
    lengths = [4, 4]
    feats = torch.randn(8, 3, HEADS, CHANNELS)
    together = sparse_attention(FakeSparse(feats, lengths)).feats
    alone = sparse_attention(FakeSparse(feats[:4], [4])).feats
    assert torch.allclose(together[:4], alone, atol=1e-6)
