NB. DC6D computational core in J: candidate duplicate grouping, historical occurrence matching, project set operations, outstanding
NB. acquisition calculations, source contribution estimates, source prioritisation and recalculation after acquisition.
NB.
NB. Data interface (the "binary-column interface" of DC6C_OPTICAL_INTEGRATION.md): the Python helper writes each needed COLUMN of the
NB. repository as a raw little-endian int64 file (no JSON, no text rows) and J reads it with 1!:1 and _3 ic straight into an integer
NB. vector.  J returns small results as the same kind of file.  Nothing here touches the file system except those column files, the
NB. repository database, catalogues or any source file are never opened by J.
NB.
NB. Input columns (one entry per exported occurrence; the export is "selected by the chosen project(s)" union "already preserved"):
NB.   occ  persistent occurrence id        src  source (catalogue snapshot) id     siz  catalogue size, _1 = not recorded
NB.   mtm  catalogue modified time ns, _1  vky  hash of the recorded volume identity       pky  hash of the exact (or folded) path
NB.   nky  hash of the folded file name    cnt  content id if verified preserved, else 0    sts  0 pending, 2 failed, 3 deferred
NB. Membership columns (one entry per project decision "include"):  mpr  project id   moc  occurrence id
NB.
NB. IMPORTANT: every hash only PROPOSES a match for planning.  Equal hashes (or equal name+size+time) are never proof of identical
NB. content; only the SHA-256 computed by Python/native code from the bytes actually read is proof.  Ranking uses these estimates and
NB. says so.
cocurrent 'dcacq'

NB. ---- binary column interface ------------------------------------------------------------------------------------------------
rdcol=: 3 : 0
b=. 1!:1 <y
if. 0=#b do. i.0 else. _3 ic b end.
)
wrcol=: 4 : 0
if. 0=#x do. '' 1!:2 <y else. (3 ic x+0) 1!:2 <y end.
i.0 0
)

NB. ---- grouping primitives -----------------------------------------------------------------------------------------------------
NB. grpid y : y a vector or table of integer keys (one row per item).  Items with equal keys get the same group number 0..G-1.
grpid=: 3 : 0
y=. ,.^:(2>#@$) y
n=. #y
if. 0=n do. i.0 return. end.
o=. /: y
s=. o { y
brk=. 1 , +./"1 (}. s) ~:"1 (}: s)
(<:+/\ brk) o} n$0
)
NB. x cntby y : x = number of groups, y = group numbers (0..x-1)  ->  how many items each group has
cntby=: 4 : 0
if. 0=#y do. x$0 return. end.
(#/.~ y) (~. y)} x$0
)
NB. x sumby k;v : sums of v by group number k
sumby=: 4 : 0
'k v'=. y
if. 0=#k do. x$0 return. end.
(k +//. v) (~. k)} x$0
)
NB. make unknown (negative) values pairwise different, so an unrecorded size or time never forms a candidate group
uniqneg=: 3 : 0
(y*y>:0) + (y<0) * _1-i.#y
)

NB. ---- the verbs named in the DC6D design -----------------------------------------------------------------------------------------
NB. cand_group nky;siz;mtm : METADATA duplicate candidates (same folded name, size and time).  Planning evidence only.
cand_group=: 3 : 0
'n s m'=. y
grpid n ,. (uniqneg s) ,. (uniqneg m)
)
NB. occ_match vky;pky : occurrences that denote the same historical file on the same recorded volume (snapshots/catalogues)
occ_match=: 3 : 0
'v p'=. y
grpid v ,. p
)
NB. set_pending sel;pres : selected occurrence ids that are not preserved
set_pending=: 3 : 0
'a b'=. y
a -. b
)
NB. proj_shared occurrence ids of several projects (with repeats): those chosen by more than one project
proj_shared=: 3 : 0
if. 0=#y do. i.0 return. end.
(~. y) #~ 1 < #/.~ y
)

NB. ---- the plan: statistics and ranking of the sources -------------------------------------------------------------------------------
RANKCOLS=: ;: 'src rank selN selB presN presB outN outB failN deferN unkN wkN wkB covB intraB uniqN uniqB sharedB sibN'

acq_rank=: 3 : 0
'OCC SRC SIZ MTM VKY PKY NKY CNT STS MPR MOC'=. y
S=. /:~ ~. SRC
K=. #S
N=. #OCC
if. 0=K do.
 (i.0) wrcol dir_dcacq_,'/rank.bin'
 (0 0 0 0 0 0) wrcol dir_dcacq_,'/summary.bin'
 (i.0) wrcol dir_dcacq_,'/proj.bin'
 return.
end.
si=. S i. SRC
selids=. ~. MOC
sel=. OCC e. selids
pres=. CNT>0
sz=. 0>.SIZ
unk=. SIZ<0
open=. sel *. -.pres
w=. open *. STS=0
f2=. open *. STS=2
f3=. open *. STS=3
cls=. cand_group NKY;SIZ;MTM
G=. 0 >. >:>./cls
covcls=. cls e. pres#cls
NB. selected / preserved / outstanding per source (logical bytes of the catalogue record)
selN=. K cntby sel#si
selB=. K sumby (sel#si);(sel#sz)
sp=. sel *. pres
presN=. K cntby sp#si
presB=. K sumby (sp#si);(sp#sz)
outN=. K cntby open#si
outB=. K sumby (open#si);(open#sz)
failN=. K cntby f2#si
deferN=. K cntby f3#si
unkN=. K cntby (open*.unk)#si
NB. planning set: pending outstanding occurrences
iw=. I. w
sw=. iw{si
cw=. iw{cls
zw=. iw{sz
cv=. iw{covcls
wkN=. K cntby sw
wkB=. K sumby sw;zw
covB=. K sumby (sw#~cv);(zw#~cv)
iu=. I. -.cv
su=. iu{sw
cu=. iu{cw
zu=. iu{zw
if. #iu do.
 pg=. grpid su,.cu
 fi=. I. (i.#pg) = pg i. pg
else.
 fi=. i.0
end.
sU=. fi{su
cU=. fi{cu
zU=. fi{zu
uniqN=. K cntby sU
uniqB=. K sumby sU;zU
intraB=. (K sumby su;zu) - uniqB
cc=. G cntby cU
mult=. 1 < cU{cc
sharedB=. K sumby (mult#sU);(mult#zU)
hist=. occ_match (iw{VKY);(iw{PKY)
hc=. (0 >. >:>./hist) cntby hist
sibN=. K cntby sw#~ 1 < hist{hc
NB. ranking: largest ESTIMATED unique contribution first, then more unique files, then the lower source id (older catalogue)
ord=. /: (-uniqB) ,. (-uniqN) ,. S
rk=. i.K
M=. S ,. rk ,. selN ,. selB ,. presN ,. presB ,. outN ,. outB ,. failN ,. deferN ,. unkN ,. wkN ,. wkB ,. covB ,. intraB ,. uniqN ,. uniqB ,. sharedB ,. sibN
M=. ord { M
M=. (i.K) (<a:;1)} M
(,M) wrcol dir_dcacq_,'/rank.bin'
NB. summary: rows, selected occurrences, pending, metadata classes, historical-file groups, occurrences chosen by several projects
(N, (#selids), (+/w), G, (0 >. >:>./hist), (#proj_shared MOC)) wrcol dir_dcacq_,'/summary.bin'
NB. per project: id, selected, preserved, outstanding, outstanding bytes, also chosen by another project
shared=. proj_shared MOC
P=. /:~ ~. MPR
pr=. i.0
for_p. P do.
 ids=. (MPR=p)#MOC
 ix=. OCC i. ids
 ok=. ix<N
 ixk=. ix#~ok
 pp=. 0<ixk{CNT
 np=. -.pp
 pr=. pr, p, (#ids), (+/pp), (+/np), (+/ np # ixk{sz), (+/ ids e. shared)
end.
pr wrcol dir_dcacq_,'/proj.bin'
i.0 0
)

NB. ---- the work list of one source and the siblings one verified read can serve -------------------------------------------------
NB. x: source id, retry level (0 pending only, 1 also failed, 2 also deferred).  Writes work.bin (pending outstanding occurrence ids of that source) and sib.bin (pairs primary,sibling: pending
NB. outstanding occurrences of OTHER sources that recorded the same volume identity, the same exact path, the same size and the
NB. same time - candidates only; Python verifies every one against the actual file before linking anything).
acq_work=: 4 : 0
'OCC SRC SIZ MTM VKY PKY NKY CNT STS MPR MOC'=. y
'sid retry'=. x
sel=. OCC e. ~. MOC
elig=. (STS=0) +. ((retry>0) *. STS=2) +. ((retry>1) *. STS=3)
w=. sel *. (CNT<1) *. elig
iw=. I. w
inA=. sid = iw{SRC
ids=. (iw#~inA){OCC
NB. keep the catalogue order of the export
ids wrcol dir_dcacq_,'/work.bin'
if. (0=#ids) +. 0=+/-.inA do.
 (i.0) wrcol dir_dcacq_,'/sib.bin'
 return.
end.
usz=. uniqneg iw{SIZ
umt=. uniqneg iw{MTM
g=. grpid (iw{VKY) ,. (iw{PKY) ,. usz ,. umt
pg=. inA#g
po=. inA#iw{OCC
ib=. I. -.inA
gb=. ib{g
hit=. gb e. pg
sibs=. hit#ib{iw{OCC
pri=. po {~ pg i. hit#gb
(,pri ,. sibs) wrcol dir_dcacq_,'/sib.bin'
i.0 0
)

NB. ---- entry point: acq_main dir -----------------------------------------------------------------------------------------------
NB. dir holds request.txt ("mode<TAB>plan" or "mode<TAB>work<TAB>source id") and the column files.  Writes done.txt last.
acq_main=: 3 : 0
dir_dcacq_=: y
try.
 req=. <;._1 TAB, (fread y,'/request.txt') -. CR,LF
 cols=. rdcol each (<y,'/') ,each ('occ.bin';'src.bin';'siz.bin';'mtm.bin';'vky.bin';'pky.bin';'nky.bin';'cnt.bin';'sts.bin';'mpr.bin';'moc.bin')
 mode=. >{.req
 if. mode-:'plan' do.
  acq_rank cols
 elseif. mode-:'work' do.
  ((".>1{req),(".>2{req)) acq_work cols
 else.
  'unknown mode' 13!:8 (3)
 end.
 'OK' 1!:2 <y,'/done.txt'
catch.
 (13!:12 '') 1!:2 <y,'/error.txt'
end.
i.0 0
)
