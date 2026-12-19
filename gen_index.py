import sys
LT=chr(60); GT=chr(62)
def e(tag, attrs=None, kids=None, self_close=False):
    a=
 if attrs:
 for k,v in attrs.items():
 if v is True: a +=   + k
 elif v not in (False,None): a +=   + k +  = + v
 if self_close: return LT + tag + a +   + GT
 c = .join(kids) if isinstance(kids, list) else (kids or )
 return LT + tag + a + GT + c + LT +  / + tag + GT
