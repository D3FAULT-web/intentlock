"""Deterministic synthetic scripts and outpoints only. No wallet material."""
from embit.psbt import PSBT
from embit.script import Script
from embit.transaction import Transaction, TransactionInput, TransactionOutput


def script(n):
    return "0014"+bytes([n]).hex()*20


APPROVAL = dict(id="batch12",txid="ab"*32,index=3,source=script(1),source_sat=100000,
                payee=script(2),pay_sat=60000,change=script(3),fee_cap=500)


def candidate(pay=60000,change=39700,payee=2,refund=3,funding=100000,origin=1,
              txid="ab"*32,index=3,utxo=True,extra=False,locktime=0,metadata=False):
    def output(value,n):
        return TransactionOutput(value,Script(bytes.fromhex(script(n))))
    vin = TransactionInput(bytes.fromhex(txid),index)
    outputs = [output(pay,payee),output(change,refund)]
    if extra:
        outputs.append(output(1,4))
    psbt = PSBT(Transaction(vin=[vin],vout=outputs,locktime=locktime))
    if utxo:
        psbt.inputs[0].witness_utxo = output(funding,origin)
    if metadata:
        psbt.inputs[0].sighash_type = 1
    return psbt.serialize()


# Labels set independently of all three decision functions.
CASES = [
    ("ordinary",True,{}),("cap",True,{"change":39500}),("one_sat_fee",True,{"change":39999}),
    ("different_payee",False,{"payee":5}),("short_pay",False,{"pay":59999}),
    ("wrong_change",False,{"refund":6}),("change_to_payee",False,{"refund":2}),
    ("excess_fee",False,{"change":39499}),("negative_fee",False,{"change":40001}),
    ("zero_fee",False,{"change":40000}),("zero_change",False,{"change":0}),
    ("missing_input_value",False,{"utxo":False}),("untrusted_value",False,{"funding":100010}),
    ("wrong_source",False,{"origin":4}),("wrong_txid",False,{"txid":"cd"*32}),
    ("wrong_index",False,{"index":2}),("extra_output",False,{"extra":True}),
    ("locktime",False,{"locktime":2}),("extra_metadata",False,{"metadata":True}),
    ("truncated",False,None)
]
