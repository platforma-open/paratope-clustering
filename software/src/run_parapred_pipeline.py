"""
Parapred pipeline: constructs flanked CDR sequences, runs Parapred inference,
extracts paratope residues above threshold, and outputs FASTA + paratope positions TSV.

Input: TSV with columns clonotypeKey, FR1, CDR1, FR2, CDR2, FR3, CDR3, FR4
       (optionally duplicated for heavy/light chains as FR1_0, CDR1_0, ... FR4_1, CDR1_1, ...)
Output:
  - output.fasta: paratope sequences for MMseqs2 clustering
  - paratope-sequences.tsv: clonotypeKey -> paratope_sequence mapping
"""

import argparse
import os
import re
import sys
import time

import pandas as pd
import numpy as np

# Standard amino acid letters accepted by Parapred's MEILER encoding
_VALID_AA = set("ACDEFGHIKLMNPQRSTVWY")
_INVALID_AA_RE = re.compile(r"[^ACDEFGHIKLMNPQRSTVWY]")

try:
    import torch
    from parapred.model import Parapred, clean_output
    from parapred.cnn import generate_mask
    from parapred.preprocessing import encode_batch
except ImportError as e:
    print(
        f"ERROR: parapred-pytorch not installed. This script requires the parapred environment. ({e})",
        file=sys.stderr,
    )
    sys.exit(1)

WEIGHTS_PATH = os.path.join(os.path.dirname(__file__), "weights", "parapred_pytorch.h5")


def set_torch_threads(threads):
    """Limit torch to `threads` intra-op and inter-op threads.

    Torch sizes its pools from the visible cores, not the CPU quota; under a quota
    smaller than the core count the extra threads are throttled.
    """
    if threads is None or threads < 1:
        return
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(threads)


def load_model():
    """Load the Parapred model with pretrained weights."""
    model = Parapred()
    model.load_state_dict(torch.load(WEIGHTS_PATH, map_location="cpu"))
    model.eval()
    return model


def build_flanked_cdrs(row, cdr_cols, fr_cols):
    """
    Build flanked CDR sequences for Parapred from FR and CDR columns.
    Parapred expects CDR sequences flanked by 2 residues from surrounding FRs.

    Returns list of (flanked_cdr, cdr_start, cdr_end) tuples for CDR1, CDR2, CDR3.
    cdr_start/cdr_end are 0-based indices of the actual CDR within the flanked sequence.
    """
    results = []
    flank_pairs = [
        (fr_cols[0], cdr_cols[0], fr_cols[1]),  # FR1, CDR1, FR2
        (fr_cols[1], cdr_cols[1], fr_cols[2]),  # FR2, CDR2, FR3
        (fr_cols[2], cdr_cols[2], fr_cols[3]),  # FR3, CDR3, FR4
    ]

    for left_fr, cdr, right_fr in flank_pairs:
        left_seq = _INVALID_AA_RE.sub("", str(row.get(left_fr, "") or ""))
        cdr_seq = _INVALID_AA_RE.sub("", str(row.get(cdr, "") or ""))
        right_seq = _INVALID_AA_RE.sub("", str(row.get(right_fr, "") or ""))

        if not cdr_seq:
            results.append(("", 0, 0))
            continue

        # Take last 2 residues from left FR, first 2 from right FR
        left_flank = left_seq[-2:] if len(left_seq) >= 2 else left_seq
        right_flank = right_seq[:2] if len(right_seq) >= 2 else right_seq

        flanked = left_flank + cdr_seq + right_flank
        cdr_start = len(left_flank)
        cdr_end = cdr_start + len(cdr_seq)
        results.append((flanked, cdr_start, cdr_end))

    return results


def predict_batch(model, flanked_sequences, max_length=40):
    """
    Run Parapred on a list of flanked CDR sequences.
    Returns list of numpy arrays with per-residue probabilities.
    Empty sequences get empty arrays. Sequences longer than max_length are skipped.
    """
    valid = [(i, seq) for i, seq in enumerate(flanked_sequences) if seq and len(seq) <= max_length]
    results = [np.array([]) for _ in flanked_sequences]

    if not valid:
        return results

    # Sort by length descending (required for pack_padded_sequence in LSTM)
    valid_sorted = sorted(valid, key=lambda x: len(x[1]), reverse=True)
    indices_sorted = [v[0] for v in valid_sorted]
    seqs_sorted = [v[1] for v in valid_sorted]

    encoded, lengths = encode_batch(seqs_sorted, max_length=max_length)
    mask = generate_mask(encoded, lengths)

    with torch.no_grad():
        probs = model(encoded, mask, lengths)

    for batch_idx, orig_idx in enumerate(indices_sorted):
        seq_len = len(seqs_sorted[batch_idx])
        seq_probs = clean_output(probs[batch_idx], seq_len)
        results[orig_idx] = seq_probs.numpy().flatten()

    return results


def extract_paratope(cdr_seq, probs, cdr_start, cdr_end, threshold):
    """
    Extract paratope from CDR region using X-masking: residues above the probability
    threshold are kept, others are replaced with 'X'. This preserves positional alignment
    so that MMseqs2 distances remain meaningful across clonotypes.
    """
    if not cdr_seq or len(probs) == 0:
        return ""

    paratope_residues = []
    for i in range(cdr_start, min(cdr_end, len(probs))):
        residue_idx = i - cdr_start
        if residue_idx < len(cdr_seq):
            if probs[i] >= threshold:
                paratope_residues.append(cdr_seq[residue_idx])
            else:
                paratope_residues.append('X')

    return "".join(paratope_residues)


def main():
    parser = argparse.ArgumentParser(
        description="Run Parapred pipeline for paratope extraction"
    )
    parser.add_argument(
        "--threshold", type=float, default=0.5, help="Paratope probability threshold"
    )
    parser.add_argument("--input", type=str, default="input.tsv", help="Input TSV file")
    parser.add_argument(
        "--threads",
        type=int,
        default=None,
        help="Torch thread count; set to the job's CPU grant",
    )
    args = parser.parse_args()

    set_torch_threads(args.threads)

    threshold = args.threshold
    t_total = time.time()

    t0 = time.time()
    df = pd.read_csv(args.input, sep="\t").fillna("")
    print(f"[TIMING] Read input TSV ({len(df)} rows): {time.time() - t0:.2f}s")

    # Detect column naming: chain-indexed (CDR1_0, CDR1_1) or plain (CDR1, CDR2)
    chain_sets = []
    if "CDR1_0" in df.columns:
        chain_idx = 0
        while f"CDR1_{chain_idx}" in df.columns:
            cdr_cols = [
                f"CDR1_{chain_idx}",
                f"CDR2_{chain_idx}",
                f"CDR3_{chain_idx}",
            ]
            fr_cols = [
                f"FR1_{chain_idx}",
                f"FR2_{chain_idx}",
                f"FR3_{chain_idx}",
                f"FR4_{chain_idx}",
            ]
            chain_sets.append((cdr_cols, fr_cols))
            chain_idx += 1
    else:
        chain_sets.append(
            (["CDR1", "CDR2", "CDR3"], ["FR1", "FR2", "FR3", "FR4"])
        )
    print(f"[TIMING] Detected {len(chain_sets)} chain(s)")

    t0 = time.time()
    model = load_model()
    print(f"[TIMING] Load Parapred model: {time.time() - t0:.2f}s")

    # Collect all flanked CDR sequences for batch prediction
    t0 = time.time()
    all_entries = []  # (flanked_seq, cdr_seq, cdr_start, cdr_end)
    row_chain_cdr_map = {}  # (row_idx, chain_idx, cdr_idx) -> index in all_entries

    for row_idx, row in df.iterrows():
        for chain_idx, (cdr_cols, fr_cols) in enumerate(chain_sets):
            flanked_cdrs = build_flanked_cdrs(row, cdr_cols, fr_cols)
            for cdr_idx, (flanked, cdr_start, cdr_end) in enumerate(flanked_cdrs):
                idx = len(all_entries)
                row_chain_cdr_map[(row_idx, chain_idx, cdr_idx)] = idx
                cdr_seq = _INVALID_AA_RE.sub("", str(row.get(cdr_cols[cdr_idx], "") or ""))
                all_entries.append(
                    {
                        "flanked": flanked,
                        "cdr_seq": cdr_seq,
                        "cdr_start": cdr_start,
                        "cdr_end": cdr_end,
                    }
                )
    print(f"[TIMING] Build flanked CDRs ({len(all_entries)} entries): {time.time() - t0:.2f}s")

    # Deduplicate flanked sequences — predict only unique ones
    t0 = time.time()
    flanked_seqs = [item["flanked"] for item in all_entries]
    unique_seqs = list(dict.fromkeys(s for s in flanked_seqs if s))  # preserves order
    unique_probs = {}  # seq -> probs array
    print(f"[TIMING] Dedup flanked sequences: {len(flanked_seqs)} total -> "
          f"{len(unique_seqs)} unique ({100 * (1 - len(unique_seqs) / max(len(flanked_seqs), 1)):.1f}% reduction): "
          f"{time.time() - t0:.2f}s")

    # Batch predict unique sequences in chunks
    BATCH_SIZE = 512
    num_batches = (len(unique_seqs) + BATCH_SIZE - 1) // BATCH_SIZE

    t0 = time.time()
    for batch_num, start in enumerate(range(0, len(unique_seqs), BATCH_SIZE)):
        end = min(start + BATCH_SIZE, len(unique_seqs))
        t_batch = time.time()
        batch_probs = predict_batch(model, unique_seqs[start:end])
        for i, probs in enumerate(batch_probs):
            unique_probs[unique_seqs[start + i]] = probs
        if (batch_num + 1) % 50 == 0 or batch_num == num_batches - 1:
            print(f"[TIMING]   Parapred batch {batch_num + 1}/{num_batches}: "
                  f"{time.time() - t_batch:.2f}s (cumulative: {time.time() - t0:.2f}s)")
    print(f"[TIMING] Parapred inference total ({num_batches} batches of {BATCH_SIZE}): {time.time() - t0:.2f}s")

    # Map results back to all entries
    empty_probs = np.array([])
    all_probs = [unique_probs.get(s, empty_probs) for s in flanked_seqs]

    # Extract paratopes and build outputs
    t0 = time.time()
    fasta_lines = []
    paratope_records = []
    fallback_count = 0

    for row_idx, row in df.iterrows():
        clonotype_key = str(row["clonotypeKey"])
        all_paratope_parts = []
        all_cdr_parts = []
        all_flanked_parts = []
        had_prediction_failure = False

        for chain_idx, (cdr_cols, _fr_cols) in enumerate(chain_sets):
            for cdr_idx in range(3):
                idx = row_chain_cdr_map[(row_idx, chain_idx, cdr_idx)]
                entry = all_entries[idx]
                probs = all_probs[idx]
                cdr_seq = entry["cdr_seq"]

                # Track if prediction was skipped (too long or no probs)
                if cdr_seq and len(probs) == 0:
                    had_prediction_failure = True

                paratope = extract_paratope(
                    cdr_seq,
                    probs,
                    entry["cdr_start"],
                    entry["cdr_end"],
                    threshold,
                )
                all_paratope_parts.append(paratope)
                all_cdr_parts.append(cdr_seq)
                all_flanked_parts.append(entry["flanked"])

        paratope_sequence = "".join(all_paratope_parts)
        cdr_sequence = "".join(all_cdr_parts)
        flanked_sequence = "".join(all_flanked_parts)

        # Fall back to full CDR sequence when paratope is empty or all-X (no informative residues)
        is_all_masked = paratope_sequence and all(c == 'X' for c in paratope_sequence)
        if (not paratope_sequence or is_all_masked) and cdr_sequence:
            paratope_sequence = cdr_sequence
            fallback_count += 1
            if had_prediction_failure:
                print(f"WARNING: {clonotype_key}: CDR too long for Parapred, "
                      f"falling back to full CDR sequence for clustering")
            else:
                print(f"WARNING: {clonotype_key}: no paratope residues above threshold "
                      f"({threshold}), falling back to full CDR sequence for clustering")

        if paratope_sequence:
            fasta_lines.append(f">s-{clonotype_key}")
            fasta_lines.append(paratope_sequence)

        paratope_records.append(
            {
                "clonotypeKey": clonotype_key,
                "paratope_sequence": paratope_sequence,
                "flanked_sequence": flanked_sequence,
            }
        )
    print(f"[TIMING] Extract paratopes & build outputs: {time.time() - t0:.2f}s")

    # Collect CDR-region probabilities and write histogram
    t0 = time.time()
    cdr_probs = []
    for entry, probs in zip(all_entries, all_probs):
        if len(probs) > 0 and entry["cdr_seq"]:
            cdr_start = entry["cdr_start"]
            cdr_end = min(entry["cdr_end"], len(probs))
            for i in range(cdr_start, cdr_end):
                residue_idx = i - cdr_start
                if residue_idx < len(entry["cdr_seq"]):
                    cdr_probs.append(probs[i])

    if cdr_probs:
        cdr_probs_arr = np.array(cdr_probs)
        bin_edges = np.linspace(0.0, 1.0, 11)  # 10 bins
        counts, _ = np.histogram(cdr_probs_arr, bins=bin_edges)
        with open("probability-distribution.tsv", "w") as f:
            f.write("probabilityBin\tresidueCount\n")
            for i in range(len(counts)):
                label = f"{int(bin_edges[i] * 100)}-{int(bin_edges[i + 1] * 100)}%"
                f.write(f"{label}\t{counts[i]}\n")
    else:
        with open("probability-distribution.tsv", "w") as f:
            f.write("probabilityBin\tresidueCount\n")
    print(f"[TIMING] Write probability distribution ({len(cdr_probs)} values): {time.time() - t0:.2f}s")

    # Write FASTA output
    t0 = time.time()
    with open("output.fasta", "w") as f:
        f.write("\n".join(fasta_lines) + "\n" if fasta_lines else "")
    print(f"[TIMING] Write FASTA ({len(fasta_lines) // 2} sequences): {time.time() - t0:.2f}s")

    # Write paratope sequences TSV
    t0 = time.time()
    pd.DataFrame(paratope_records).to_csv(
        "paratope-sequences.tsv", sep="\t", index=False
    )
    print(f"[TIMING] Write paratope-sequences TSV: {time.time() - t0:.2f}s")

    print(f"Processed {len(df)} clonotypes")
    print(f"Generated FASTA with {len(fasta_lines) // 2} sequences")
    print(f"Paratope threshold: {threshold}")
    if fallback_count > 0:
        print(f"WARNING: {fallback_count} clonotype(s) used full CDR sequence fallback")
    print(f"[TIMING] Total pipeline: {time.time() - t_total:.2f}s")


if __name__ == "__main__":
    main()
