NB. Shared Stage 4B utilities. No source-file content access.
coclass 'cataloguearrayutils'
quote=: 3 : 0
assert. -. ({.a.) e. y
'''' , (y rplc '''';'''''') , ''''
)
integer=: 3 : 0
assert. (3!:0 y) e. 1 4
y
)
validuuid=:3 :0
if. 36~:#y do. 0 return. end.
dashes=.8 13 18 23
(*./'-'=dashes{y)*.*./(((i.36)-.dashes){y)e.'0123456789abcdef'
)
NB. Exact sum. Non-negative int64 values (file sizes) take a fast path that adds 32-bit halves in plain int64
NB. (cannot overflow below 2^31 values) and combines once in extended precision; everything else (extended,
NB. negative, boolean, empty) uses the original +/ x: y arithmetic, so the result is always the same exact value.
exactsum=: 3 : 0
if. 0=#y do. x: 0 return. end.
if. (4 ~: 3!:0 y) +. 0 > <./ y do. +/ x: y return. end.
(4294967296 * x: +/ _32 (33 b.) y) + x: +/ 4294967295 (17 b.) y
)
NB. Vectorised split of a boxed list of '/' paths into names;<dirs, identical to `basename each` and
NB. `dirname each` (last component after the final '/', and everything before it; no slash => empty dir).
NB. Works on chunks of at most 200000 paths to bound transient memory.
splitchunk=: 3 : 0
N=. #y
lens=. # &> y
flat=. ; y
starts=. 0, }: +/\ lens
NB. dyadic I. needs strictly increasing boundaries and has differed on values equal to a boundary:
NB. look rows up among the non-empty ones only and probe the boundary convention once.
nonempty=. I. lens>0
strictless=. 1 = 0 1 I. 1
rowof=. nonempty {~ <:@((nonempty { starts)&I.)@:(+&strictless)
pos=. I. flat = '/'
ls=. N $ _1
if. #pos do.
  row=. rowof pos
  isend=. 1 (_1)} row ~: 1 |. row
  ls=. (isend # pos - row { starts) (isend # row)} ls
end.
nmoff=. >: ls
nmstart=. starts + nmoff
nmlen=. lens - nmoff
dirlen=. 0 >. ls
mark=. (#flat) $ 0=1
mark=. 1 ((I. lens>0) { starts)} mark
mark=. 1 ((I. nmlen>0) { nmstart)} mark
segs=. mark <;.1 flat
sp=. I. mark
srow=. rowof sp
isname=. (sp = srow { nmstart) *. 0 < srow { nmlen
isdir=. (sp = srow { starts) *. 0 < srow { dirlen
names=. N $ <''
names=. (isname # segs) (I. nmlen>0)} names
dirs=. N $ <''
dirs=. (}:&.> isdir # segs) (I. dirlen>0)} dirs
names;<dirs
)
splitpaths=: 3 : 0
if. 200000 >: #y do. splitchunk y return. end.
nm=. 0$a:
dr=. 0$a:
for_s. 200000 * i. >. (#y) % 200000 do.
  r=. splitchunk (s + i. 200000 <. (#y) - s) { y
  nm=. nm,0{::r
  dr=. dr,1{::r
end.
nm;<dr
)
slashdir=:3 : 'y,(0<#y)#''/'''
normalizepath=:3 : 'y rplc ''\'';''/'''
rawprefix=:3 :0
positions=.I.y e.'/\'
if. #positions do. (>:>{:positions){.y else. '' end.
)
basename=: 3 : '> {: <;._1 ''/'',y'
dirname=: 3 : 0
p=. y i: '/'
if. p=#y do. '' else. p{.y end.
)
extname=: 3 : 0
p=. y i: '.'
if. p=#y do. '' else. p}.y end.
)
ancestors=:3 :0
result=.<''
current=.''
if. 0=#y do. result return. end.
for_part.<;._1 '/',y do.
 current=.current,((0<#current)#'/'),>part
 result=.result,<current
end.
result
)

NB. Recorded legacy wall time, not an invented timezone conversion.
NB. ISO date or seconds, optional 1..9 fractional digits. Invalid -> unknown.
parsetime=: 3 : 0
try.
  assert. (#y) e. 10,19+i.11
  assert. '-'-:4{y
  assert. '-'-:7{y
  assert. *./(0 1 2 3 5 6 8 9{y)e.'0123456789'
  yr=. 0".4{.y
  mo=. 0".5 6{y
  dy=. 0".8 9{y
  assert. (mo>:1)*.(mo<:12)*.(dy>:1)*.(dy<:31)
  leap=. (0=400|yr)+.((0=4|yr)*.0~:100|yr)
  assert. dy<:(31,(28+leap),31 30 31 30 31 31 30 31 30 31){~<:mo
  yy=. yr-mo<:2
  era=. <.yy%400
  yoe=. yy-400*era
  mp=. mo+9-12*mo>2
  doy=. (<.((153*mp)+2)%5)+dy-1
  days=. (146097*era)+(365*yoe)
  days=. days+<.yoe%4
  days=. days-<.yoe%100
  days=. days+doy
  days=. days-719468
  seconds=. 0
  fraction=. 0
  if. 10<#y do.
    assert. (10{y)e.' T'
    assert. ':'=13{y
    assert. ':'=16{y
    assert. *./(11 12 14 15 17 18{y)e.'0123456789'
    hh=.0".11 12{y
    mm=.0".14 15{y
    ss=.0".17 18{y
    assert. (hh<24)*.(mm<60)*.ss<60
    seconds=. (hh*3600)+(mm*60)+ss
    if. 19<#y do.
      assert. '.'=19{y
      frac=.20}.y
      assert. (1<:#frac)*.(#frac)<:9
      assert. *./frac e.'0123456789'
      fraction=.0".9{.frac,9#'0'
    end.
  end.
  value=. fraction+1000000000x*((86400x*days)+seconds)
  assert. (value>:_9223372036854775808x)*.value<:9223372036854775807x
  whole=. (86400*days)+seconds
  if. whole<0 do.
    result=. (1000000000*>:whole)-(1000000000-fraction)
  else.
    result=. fraction+1000000000*whole
  end.
  1;result
catch. 0;0 end.
)
NB. Phase duration in private runtime; never written to catalogue metadata.
logtime=:4 :0
try.
 if. #cancelpath do.
  (x,TAB,(":(6!:1'')-y),LF) fappend (dirname cancelpath),'/load-timings.tsv'
 end.
catch. NB. Optional diagnostics must not stop browsing.
end.
)

NB. ---- Case-insensitive ordering (r8, GUI-06) -----------------------------------------------------------------
NB. Sort keys for UTF-8 names. Folds ASCII A-Z, the Latin-1 letters A-grave..Thorn (U+00C0-U+00DE except the
NB. multiplication sign), OE ligature and Y-diaeresis, which cover the English and French names in these catalogues.
NB. Every other character keeps its bytes (so it still sorts by code point, because UTF-8 preserves that order).
NB. The fold is byte-for-byte length preserving, so it is one vectorised pass over the whole pool.
casefoldblob=:3 :0
b=.a.i.y
prev=.0,}:b
b=.b+32*(b>:65)*.b<:90
b=.b+32*(prev=195)*.(b>:128)*.(b<:158)*.b~:151
b=.b+(prev=197)*.b=146
isy=.(prev=197)*.b=184
b=.b+7*isy
b=.b-2*(1|.isy)*.b=197
a.{~b
)
NB. y: boxed UTF-8 names (may contain empty names). Result: boxed folded keys, same count and order.
NB. A NUL never occurs in a file or folder name, so it is a safe separator for the single-pass fold.
casefoldkeys=:3 :0
if. 0=#y do. y return. end.
<;._2 casefoldblob ;y,&.>{.a.
)
NB. Rank of every pool entry in case-insensitive order; names that differ only in case are ordered by their exact
NB. bytes, so ranks are unique, deterministic and sorting rows by rank equals sorting the names this way.
ciranks=:3 :0
if. 0=#y do. i.0 return. end.
/:/: (casefoldkeys y),&.>({.a.),&.>y
)

cocurrent 'base'
