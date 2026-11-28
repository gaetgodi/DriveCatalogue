NB. DC6D2A computational core in J for information DISCOVERY: grouping of search results (by file name; by name and exact size; by name, size
NB. and modified time; by source catalogue; or one group per occurrence), group statistics, group ordering, and source summaries (which
NB. catalogues hold the information of interest, ranked by occurrence count, information groups covered or logical bytes).
NB.
NB. Same binary-column interface as catalogue_acquire.ijs: the Python helper writes each column of the matching occurrences as a raw
NB. little-endian int64 file; J reads them with 1!:1 and _3 ic and writes its results back the same way.  Nothing in here opens a
NB. catalogue, a drive or a file.  Groups are METADATA groups: equal name (case-folded), size and time make occurrences similar, never
NB. proven identical; an unrecorded size or time never groups with anything (each such occurrence stays its own group).
NB.
NB. Columns (one entry per matching occurrence, in the order the helper collected them):
NB.   src  catalogue (source) index 0..K-1        row  row id in that catalogue's browser index
NB.   nam  dense id of the case-folded file name  exa  dense id of the exact file name spelling
NB.   siz  logical size, _1 = not recorded         mtm  modified time ns        mkn  1 if the time is recorded
NB.   nrk  rank of the folded name in the sort order of names
NB. The generated run script loads catalogue_acquire.ijs first (grpid, cntby, sumby, uniqneg, rdcol, wrcol are reused from it).
cocurrent 'dcdisc'
coinsert 'dcacq'

NB. wrcol for tables: written row by row as one flat int64 vector (the acquire version takes vectors only)
wrcol=: 4 : 0
if. 0=#x do. '' 1!:2 <y else. (3 ic , x+0) 1!:2 <y end.
i.0 0
)

NB. ---- helpers -----------------------------------------------------------------------------------------------------------------------
NB. x minmaxby k;v : per group 0..x-1 the smallest and largest v, and whether the group has any v at all
minmaxby=: 4 : 0
'k v'=. y
mins=. maxs=. has=. x$0
if. #k do.
 o=. /: k ,. v
 ks=. o { k
 vs=. o { v
 first=. 1 , (}. ks) ~: (}: ks)
 last=. ((}. ks) ~: (}: ks)) , 1
 mins=. (first # vs) (first # ks) } mins
 maxs=. (last # vs) (last # ks) } maxs
 has=. 1 (~. k) } has
end.
mins;maxs;has
)
NB. x distinctby g;i : per group 0..x-1 how many distinct items i it holds
distinctby=: 4 : 0
'g i' =. y
if. 0=#g do. x$0 return. end.
p=. grpid g ,. i
first=. I. (i.#p) = p i. p
x cntby first { g
)
NB. unrecorded times sort lowest
LOWEST=: _4611686018427387904

NB. ---- the group key of each mode ----------------------------------------------------------------------------------------------------
dsc_key=: 3 : 0
select. MODE
case. 'occ' do. i.N
case. 'name' do. NAM
case. 'namesize' do. NAM ,. uniqneg SIZ
case. 'namesizedate' do. NAM ,. (uniqneg SIZ) ,. MKN ,. (MKN * MTM) ,. (-.MKN) * i.N
case. 'catalogue' do. SRC
case. do. 'unknown grouping' 13!:8 (3)
end.
)

NB. ---- dsc_group: groups, statistics and ordering ----------------------------------------------------------------------------------------
NB. Writes  gout.bin  (14 integers per group, in display order), ord.bin (occurrence indices grouped, in display order),
NB.         gid.bin   (display group number of every occurrence), tot.bin (overall statistics).
GCOLS=: ;: 'first start cnt nsrc nspell smin smax shas tmin tmax thas bytes nunk nrk'
dsc_group=: 3 : 0
if. 0=N do.
 (i.0) wrcol dir_dcdisc_,'/gout.bin'
 (i.0) wrcol dir_dcdisc_,'/ord.bin'
 (i.0) wrcol dir_dcdisc_,'/gid.bin'
 (9#0) wrcol dir_dcdisc_,'/tot.bin'
 return.
end.
gid0=. grpid dsc_key ''
G=. >: >./ gid0
cnt=. G cntby gid0
nsrc=. G distinctby gid0;SRC
nspell=. G distinctby gid0;EXA
kn=. SIZ >: 0
'smin smax shas'=. G minmaxby (kn#gid0);(kn#SIZ)
tk=. MKN = 1
'tmin tmax thas'=. G minmaxby (tk#gid0);(tk#MTM)
bytes=. G sumby gid0;(0 >. SIZ)
nunk=. G cntby (-.kn)#gid0
first=. gid0 i. i.G
nrkg=. first { NRK
pk=. first { (MODE-:'catalogue') { NRK ,: SRC
select. SORT
case. 'name' do. key=. pk
case. 'count' do. key=. cnt
case. 'sources' do. key=. nsrc
case. 'size' do. key=. (shas * smax) + (-.shas) * _1
case. 'modified' do. key=. (thas * tmax) + (-.thas) * LOWEST
case. 'bytes' do. key=. bytes
case. do. key=. pk
end.
sgn=. DESC { 1 , _1
go=. /: ((sgn * key) ,. nrkg ,. smin ,. tmin ,. first)
pos=. go i. i.G
gid=. gid0 { pos
ord=. /: gid ,. SRC ,. ROW
sc=. go { cnt
start=. 0 , }: +/\ sc
rows=. (go{first) ,. start ,. sc ,. (go{nsrc) ,. (go{nspell) ,. (go{smin) ,. (go{smax) ,. (go{shas) ,. (go{tmin) ,. (go{tmax) ,. (go{thas) ,. (go{bytes) ,. (go{nunk) ,. go{nrkg
rows wrcol dir_dcdisc_,'/gout.bin'
ord wrcol dir_dcdisc_,'/ord.bin'
gid wrcol dir_dcdisc_,'/gid.bin'
tmn=. tmx=. 0
if. +/ tk do.
 tmn=. <./ tk # MTM
 tmx=. >./ tk # MTM
end.
(N, G, (#~.SRC), (+/ 0 >. SIZ), (+/ SIZ<0), tmn, tmx, (+/ tk), #~.EXA) wrcol dir_dcdisc_,'/tot.bin'
i.0 0
)

NB. ---- dsc_sources: which catalogues hold the information of interest ------------------------------------------------------------------------
NB. The information of interest is the set of display groups in selg.bin (all groups when it is empty).  Writes srcout.bin (one row per
NB. catalogue that holds any of it, ranked), seltot.bin, and occsel.bin (the occurrences of the selection in display order, restricted
NB. to one catalogue when FILTER >: 0 and cut to the first CAP).
SRCCOLS=: ;: 'src occ grp bytes tmin tmax thas nunk'
dsc_sources=: 3 : 0
GID=. rdcol dir_dcdisc_,'/gid.bin'
ORD=. rdcol dir_dcdisc_,'/ord.bin'
SELG=. rdcol dir_dcdisc_,'/selg.bin'
m=. (0<#SELG) { (N$1) ,: (GID e. SELG)
if. 0=+/m do.
 (i.0) wrcol dir_dcdisc_,'/srcout.bin'
 (0 0 0) wrcol dir_dcdisc_,'/seltot.bin'
 (i.0) wrcol dir_dcdisc_,'/occsel.bin'
 return.
end.
ms=. m # SRC
S=. /:~ ~. ms
K=. #S
si=. S i. ms
mg=. m # GID
mz=. m # SIZ
mt=. m # MTM
mk=. m # MKN
occ=. K cntby si
grp=. K distinctby si;mg
bytes=. K sumby si;(0 >. mz)
kk=. mk = 1
'tmin tmax thas'=. K minmaxby (kk#si);(kk#mt)
nunk=. K cntby (mz<0)#si
select. RANKBY
case. 'occ' do. key=. occ ,. grp
case. 'groups' do. key=. grp ,. occ
case. 'bytes' do. key=. bytes ,. occ
case. do. key=. occ ,. grp
end.
go=. /: ((- key) ,. S)
rows=. (go{S) ,. (go{occ) ,. (go{grp) ,. (go{bytes) ,. (go{tmin) ,. (go{tmax) ,. (go{thas) ,. go{nunk
rows wrcol dir_dcdisc_,'/srcout.bin'

NB. the selection's occurrences in display order, optionally on one catalogue only
oo=. ORD #~ m { ~ ORD
if. FILTER >: 0 do. oo=. oo #~ FILTER = oo { SRC end.
((#~. mg) , (+/ m) , #oo) wrcol dir_dcdisc_,'/seltot.bin'
((CAP <. #oo) {. oo) wrcol dir_dcdisc_,'/occsel.bin'
i.0 0
)

NB. ---- entry point: dsc_main dir ----------------------------------------------------------------------------------------------------------
NB. dir holds request.txt (mode TAB args...) and the column files.  Modes:  group MODE SORT DESC   |   sources RANKBY FILTER CAP
dsc_main=: 3 : 0
dir_dcdisc_=: y
try.
 req=. <;._1 TAB, (fread y,'/request.txt') -. CR,LF
 'SRC ROW NAM EXA SIZ MTM MKN NRK'=: rdcol each (<y,'/') ,each ('src.bin';'row.bin';'nam.bin';'exa.bin';'siz.bin';'mtm.bin';'mkn.bin';'nrk.bin')
 N=: #SRC
 mode=. >{.req
 if. mode-:'group' do.
  MODE=: >1{req
  SORT=: >2{req
  DESC=: ". >3{req
  dsc_group ''
 elseif. mode-:'sources' do.
  RANKBY=: >1{req
  FILTER=: ". >2{req
  CAP=: ". >3{req
  dsc_sources ''
 else.
  'unknown mode' 13!:8 (3)
 end.
 'OK' 1!:2 <y,'/done.txt'
catch.
 (13!:12 '') 1!:2 <y,'/error.txt'
end.
i.0 0
)
