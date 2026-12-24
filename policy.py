"""Offline PSBT preflight for a narrow, unsigned fixture profile."""
from hashlib import sha256
import json
import re
from embit.psbt import PSBT

LIMIT = 4096
MAX_SAT = 21_000_000 * 100_000_000
FIELDS = set("id txid index source source_sat payee pay_sat change fee_cap".split())


def canon(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)


def digest(b):
    return sha256(b).hexdigest()


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate field")
    return dict(pairs)


def valid_id(name):
    return isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,48}",name)


def validate(p):
    if not isinstance(p,dict) or set(p) != FIELDS or not valid_id(p["id"]):
        raise ValueError("Invalid approval structure")
    if not isinstance(p["txid"],str) or not re.fullmatch("[0-9a-f]{64}",p["txid"]):
        raise ValueError("Invalid transaction identifier")
    if type(p["index"]) is not int or not 0 <= p["index"] < 0xffffffff:
        raise ValueError("Invalid output index")
    scripts = [p[k] for k in ("source","payee","change")]
    if not all(isinstance(s,str) and re.fullmatch("0014[0-9a-f]{40}",s) for s in scripts):
        raise ValueError("Only native witness-v0 key-hash scripts supported")
    if len(set(scripts)) != 3:
        raise ValueError("Overlapping script roles")
    if any(type(p[k]) is not int or not 0 < p[k] <= MAX_SAT for k in ("source_sat","pay_sat","fee_cap")):
        raise ValueError("Invalid satoshi amount")
    if p["source_sat"] <= p["pay_sat"] + p["fee_cap"]:
        raise ValueError("Insufficient room for positive change")


def evaluate(raw, p):
    """Only a canonical PSBTv0 with exactly one witness UTXO is in scope."""
    if not raw or len(raw)>LIMIT:
        return "SIZE"
    # Bound all variable-length fields before decoding this fixed fixture layout.
    if (len(raw) != 159 or raw[:8] != b"psbt\xff\x01\x00\x71" or
            raw[12] != 1 or raw[49] != 0 or raw[54] != 2 or
            any(raw[i] != 22 for i in (63, 94, 133)) or
            raw[121:125] != b"\x00\x01\x01\x1f" or raw[156:] != bytes(3)):
        return "PROFILE"
    try:
        psbt = PSBT.parse(raw)
        tx = psbt.tx
        if len(tx.vin)!=1 or len(tx.vout)!=2 or psbt.version is not None:
            return "PROFILE"
        coin = psbt.inputs[0].witness_utxo
        if coin is None:
            return "NO_UTXO"
        # Reconstruct only the allowed fields. Reject additional metadata,
        # signatures, alternate encodings and unsupported transaction options.
        clean = PSBT(tx)
        clean.inputs[0].witness_utxo = coin
        if clean.serialize()!=raw:
            return "EXTRA_FIELDS"
        vin = tx.vin[0]
        if (tx.version,tx.locktime,vin.sequence) != (2,0,0xffffffff):
            return "TX_OPTIONS"
        if vin.txid.hex()!=p["txid"] or vin.vout!=p["index"]:
            return "OUTPOINT"
        if (coin.value,coin.script_pubkey.data.hex()) != (p["source_sat"],p["source"]):
            return "UNTRUSTED_INPUT"
        pay, change = tx.vout
        if pay.script_pubkey.data.hex()!=p["payee"]:
            return "RECIPIENT"
        if pay.value != p["pay_sat"]:
            return "AMOUNT"
        if change.script_pubkey.data.hex()!=p["change"] or change.value<=0:
            return "CHANGE"
        if not 0 < p["source_sat"] - pay.value - change.value <= p["fee_cap"]:
            return "FEE"
        return "MATCH"
    except Exception:
        return "INVALID_ENCODING"
