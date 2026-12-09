import torch
from transformers import GPT2Config,GPT2LMHeadModel,PreTrainedTokenizerFast
from tokenizers import Tokenizer,models,pre_tokenizers
vocab={t:i for i,t in enumerate(['[UNK]','[PAD]','[BOS]','[EOS]']+[chr(97+i) for i in range(26)]+['.','!'])}; tok=Tokenizer(models.WordLevel(vocab,unk_token='[UNK]')); tok.pre_tokenizer=pre_tokenizers.Whitespace(); hf=PreTrainedTokenizerFast(tokenizer_object=tok,unk_token='[UNK]',pad_token='[PAD]',bos_token='[BOS]',eos_token='[EOS]'); hf.save_pretrained('/model'); torch.manual_seed(42); m=GPT2LMHeadModel(GPT2Config(vocab_size=32,n_positions=64,n_embd=32,n_layer=1,n_head=4,bos_token_id=2,eos_token_id=3,pad_token_id=1)); m.save_pretrained('/model',safe_serialization=True);print('BC01D_PASS')
