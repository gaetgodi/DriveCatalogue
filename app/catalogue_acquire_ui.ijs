NB. DC6D Consolidation workspace: ONE window that shows the whole consolidation workflow - Project (what do I want to preserve), Repository
NB. (where), Acquisition (which source next), Progress (what is preserved, what remains) and Reconstruction (later) - with the active project
NB. and repository always visible and a button for the next sensible action. All work happens in the browse helper (catalogue_acquire*.py,
NB. J calculation in catalogue_acquire.ijs); this file shows results and sends the owner's choices. It also holds the small
NB. cross-window refresh (dcnotify) so that a change made in one window appears in the others without closing and reopening anything.
cocurrent 'catalogueapp'
acqwaiting=:0
acqtexts=:0$a:
acqpending=:''
acqmessage=:''
acqsaved=:0$a:
acqproject=:''
acqrepo=:''
acqreponame=:''
acqassociated=:0
acqnextkey=:''
acqnexttext=:''
acqplanstatus=:'none'
acqrec=:''
acqsrc=:0$a:
acqinfo=:0$a:
acqdrives=:0$a:
acqdrivelabels=:0$a:
acqselid=:''
acqsummary=:''
acqmediastatus=:''
acqrunning=:0
dcquiet=:0
dcwant=:0$a:

ACQFORM=:0 :0
pc acq;pn "Drive Catalogue — Consolidation workspace";
bin v;
cc acqintro static;cn "Consolidation in one place: decide WHAT to preserve (Project), choose WHERE (Repository), then acquire source by source and watch the Progress. Help (F1) explains every step.";
cc acqprojline static;cn "1  Project - reading the workspace state";
cc acqrepoline static;cn "2  Repository - reading the workspace state";
cc acqassocline static;cn "Reading the workspace state";
bin h;cc acqprojlabel static;cn "Project";cc acqproject combobox;set acqproject sizepolicy expanding fixed;cc acqcons button;cn "Projects and decisions...";cc acqrepobtn button;cn "Repository...";cc acqassoc button;cn "Associate project with repository";bin z;
cc acqnextline static;cn "NEXT STEP:  reading the workspace state";
bin h;cc acqnextbtn button;cn "Do the next step";cc acqplanbtn button;cn "Recalculate priorities";bin s;bin z;
bin h;
bin v;cc acqk1l static;cn "Selected occurrences";cc acqk1 static;cn "-";bin z;
bin v;cc acqk2l static;cn "Verified preserved";cc acqk2 static;cn "-";bin z;
bin v;cc acqk3l static;cn "Still outstanding";cc acqk3 static;cn "-";bin z;
bin v;cc acqk4l static;cn "Estimated new content";cc acqk4 static;cn "-";bin z;
bin v;cc acqk5l static;cn "Physical size in repository";cc acqk5 static;cn "-";bin z;
bin v;cc acqk6l static;cn "Free space";cc acqk6 static;cn "-";bin z;
bin z;
cc acqplanlabel static;cn "3  Acquisition - which source should I process next? (ranked by ESTIMATED new content; the recommendation is advice, any source may be chosen)";
minwh 900 150;cc acqsources listbox;set acqsources sizepolicy expanding expanding;
minwh 900 120;cc acqdetail editm readonly;
bin h;cc acqdrivelabel static;cn "Drive or disc holding the selected source";cc acqdrive combobox;set acqdrive sizepolicy expanding fixed;cc acqrefreshdrives button;cn "Refresh drives";cc acqcheck button;cn "Check media";bin z;
cc acqmedia static;cn "Media check: not done yet. Choose the drive that holds the selected source, then press Check media.";
bin h;cc acqconfirm checkbox;cn "I confirm the inserted disc or drive is the one catalogued as the selected source";cc acqpartial checkbox;cn "Proceed even if repository space may run out";bin z;
bin h;cc acqrun button;cn "Acquire selected source";cc acqretry button;cn "Retry failed";cc acqretryall button;cn "Retry failed and deferred";cc acqdefer button;cn "Defer failures";cc acqcancel button;cn "Cancel";bin z;
cc acqproglabel static;cn "4  Progress - what has been preserved and what remains";
minwh 900 70;cc acqprog editm readonly;
minwh 900 150;cc acqsum editm readonly;
cc acqrecon static;cn "5  Reconstruction - recreating historical folders from the repository is a later stage (not part of this version).";
bin h;cc acqhelpbtn button;cn "Help (F1)";bin s;cc acqclose button;cn "Close";bin z;
cc acqstatus static;cn "Reading the workspace state";
bin z;
)

NB. ---- helpers ----------------------------------------------------------------------------------------------------------------
acqwin=:3 :0
wdisparent 'acq'
)
acqset=:4 :0
NB. x: control, y: single-line text
if. acqwin '' do.
 wd 'psel acq'
 wd 'set ',x,' text *',display y
 wd 'psel catalogue'
end.
i.0 0
)
acqsetm=:4 :0
NB. x: control, y: text with LF line ends (kept)
if. acqwin '' do.
 t=.utf8 y
 t=.' ' (I.t e.(0 1 9 13 127){a.)}t
 wd 'psel acq'
 wd 'set ',x,' text *',t
 wd 'psel catalogue'
end.
i.0 0
)
acqsay=:3 :0
acqmessage=:y
'acqstatus' acqset y
)
acqget=:3 :0
wd 'psel acq'
r=.dtb dltb wd 'get ',y,' text'
wd 'psel catalogue'
r
)
acqidx=:3 :0
wd 'psel acq'
r=.{.(0".wd 'get ',y,' select'),_1
wd 'psel catalogue'
r
)
acqchecked=:3 :0
wd 'psel acq'
r=.0".wd 'get ',y,' value'
wd 'psel catalogue'
r
)
acqfill=:4 :0
NB. x: control, y: boxed lines (the window must be selected)
if. 0=#y do. wd 'set ',x,' items' else. wd 'set ',x,' items ',; (DEL,each display each y),each DEL end.
i.0 0
)
acqsel=:3 :0
NB. the selected source row as a boxed Q line, or '' when none
ix=.acqidx 'acqsources'
if. (ix<0)+.ix>:#acqsrc do. '' else. >ix{acqsrc end.
)
acqsrctext=:3 :0
r=.''
for_f. acqsrc do. r=.r,(unhex >2{>f),LF end.
r
)
acqselected=:3 :0
q=.acqsel ''
if. 0=#q do. '' else. unhex >1{q end.
)
acqdriveroot=:3 :0
ix=.acqidx 'acqdrive'
if. (ix<0)+.ix>:#acqdrives do. '' else. >ix{acqdrives end.
)

NB. ---- controls ---------------------------------------------------------------------------------------------------------------
acqenable=:3 :0
NB. y: 1 = no request running
if. -.acqwin '' do. i.0 0 return. end.
q=.acqsel ''
havesrc=.0<#q
pend=.attn=.0
if. havesrc do.
 pend=.0<0".unhex >5{q
 attn=.0<0".unhex >6{q
end.
cur=.acqplanstatus-:'current'
drv=.0<#acqdriveroot ''
wd 'psel acq'
wd 'set acqproject enable ',":y
wd 'set acqcons enable ',":y
wd 'set acqrepobtn enable ',":y
wd 'set acqassoc enable ',":y*.(0<#acqproject)*.(0<#acqrepo)
wd 'set acqplanbtn enable ',":y*.acqassociated
wd 'set acqnextbtn enable ',":y*.(0<#acqnextkey)*.-.acqnextkey-:'done'
wd 'set acqsources enable ',":y
wd 'set acqrefreshdrives enable ',":y
wd 'set acqcheck enable ',":y*.havesrc*.drv
wd 'set acqrun enable ',":y*.cur*.pend*.drv
wd 'set acqretry enable ',":y*.cur*.attn*.drv
wd 'set acqretryall enable ',":y*.cur*.attn*.drv
wd 'set acqdefer enable ',":y*.cur*.attn
wd 'set acqcancel enable ',":-.y
wd 'psel catalogue'
i.0 0
)
acqworkcontrols=:3 :0
if. 3=4!:0<'acqenable' do. acqenable y end.
i.0 0
)
acqshow=:3 :0
if. -.acqwin '' do. i.0 0 return. end.
keep=.acqselid
wd 'psel acq'
'acqproject' acqfill acqsaved
if. #acqsaved do.
 ix=.acqsaved i. <acqproject
 if. ix<#acqsaved do. wd 'set acqproject select ',":ix end.
end.
rows=.0$a:
for_f. acqsrc do. rows=.rows,<unhex >2{>f end.
'acqsources' acqfill rows
if. #acqsrc do.
 ids=.0$a:
 for_f. acqsrc do. ids=.ids,<unhex >1{>f end.
 pick=.ids i. <keep
 if. pick=#ids do. pick=.ids i. <acqrec end.
 if. pick=#ids do. pick=.0 end.
 wd 'set acqsources select ',":pick
end.
'acqdrive' acqfill acqdrivelabels
if. #acqdrivelabels do. wd 'set acqdrive select 0' end.
wd 'psel catalogue'
'acqprojline' acqset '1  Project - what do I want to preserve?     ',(0=#acqproject){::acqproject;'NOT SELECTED - choose a saved project below, or create one with Projects and decisions...'
'acqrepoline' acqset '2  Repository - where do I want to preserve it?     ',(0=#acqrepo){::((acqrepo),(0<#acqreponame)#'   (',acqreponame,')');'NOT SELECTED - use Repository... to create or open one'
assoc=.(0=#acqproject)+.0=#acqrepo
'acqassocline' acqset ((assoc){::(acqassociated{::'Not yet associated: the repository does not know this project''s selection yet.';'Associated: the repository follows the project''s selection (no drive is read by association).');'Association needs both a project and a repository.')
'acqnextline' acqset 'NEXT STEP:  ',acqnexttext
acqdetailshow''
acqinfoshow''
acqkpishow ''
acqenable -.busy
i.0 0
)
acqkpishow=:3 :0
for_i. 1+i.6 do.
 ('acqk',":i) acqset (('k',":i) msget acqtexts)
end.
i.0 0
)
acqdetailshow=:3 :0
q=.acqsel ''
if. 0=#q do.
 'acqdetail' acqsetm 'Select a source in the list to see its estimated and verified figures.'
else.
 'acqdetail' acqsetm unhex >3{q
 acqselid=:unhex >1{q
end.
i.0 0
)
acqinfoshow=:3 :0
t=.''
for_u. acqinfo do. t=.t,(unhex >1{>u),LF end.
if. #acqsummary do. t=.t,LF,acqsummary end.
if. 0=#t do. t=.'Nothing has been preserved yet.' end.
'acqsum' acqsetm t
i.0 0
)
acqprog=:3 :0
if. acqwaiting do.
 if. 'acq_run'-:acqpending do. 'acqprog' acqsetm y rplc ' • ';LF else. 'acqstatus' acqset y end.
end.
i.0 0
)

NB. ---- requests ---------------------------------------------------------------------------------------------------------------
acqrequest=:4 :0
NB. x: operation (acq_<x> on the helper); y: boxed key;value pairs
if. busy do. i.0 0 return. end.
acqpending=:'acq_',x
invpending=:'acq_',x
acqwaiting=:1
'inv' request (<'op';'acq_',x),y
)
acqquiet=:4 :0
NB. a refresh caused by a change somewhere else: its reply must not notify the other windows again
dcquiet=:1
x acqrequest y
)

NB. ---- window -----------------------------------------------------------------------------------------------------------------
acqopenwindow=:3 :0
if. busy do. i.0 0 return. end.
if. acqwin '' do.
 wd 'psel acq;pshow;ptop'
else.
 wd 'psel catalogue'
 rect=.wdqform''
 wd ACQFORM
 wd 'psel acq'
 wd 'set acqcancel enable 0'
 for_i. 1+i.6 do. wd 'set acqk',(":i),' stylesheet "font-size:14pt;font-weight:bold;"' end.
 wd 'setfocus acqnextbtn'
 pos=.(30+2{.rect),(960>.(2{rect)-40),(840>.(3{rect)-40)
 wd 'pmove ',(":pos),';pshow'
 wd 'psel catalogue'
end.
acqsummary=:''
'acqprog' acqsetm 'No acquisition is running.'
'state' acqrequest 0$a:
i.0 0
)
acqclosewindow=:3 :0
if. acqwin '' do. wd 'psel acq;pclose' end.
wd 'psel catalogue'
i.0 0
)
acq_close=:acqclosewindow
acq_acqclose_button=:acqclosewindow
acq_f1_fkey=:3 :0
helpopen 'WORKSPACE'
)
acq_acqhelpbtn_button=:acq_f1_fkey
catalogue_acqshow_button=:acqopenwindow
acq_acqcancel_button=:3 :0
catalogue_cancel_button''
)

NB. ---- replies ----------------------------------------------------------------------------------------------------------------
acqfail=:3 :0
acqwaiting=:0
acqrunning=:0
acqsay 'Stopped: ',400{.y
acqenable 1
i.0 0
)
acqreply=:3 :0
'texts nums rows ulines qlines'=.y
acqwaiting=:0
op=.acqpending
if. op-:'acq_drives' do.
 acqdrives=:0$a:
 acqdrivelabels=:0$a:
 for_q. qlines do.
  f=.>q
  acqdrives=:acqdrives,<unhex >1{f
  acqdrivelabels=:acqdrivelabels,<unhex >2{f
 end.
 acqshow''
 acqsay 'Drives refreshed. Choose the drive that holds the selected source. A drive letter is never used as proof of identity.'
 i.0 0 return.
end.
if. op-:'acq_check' do.
 acqmediastatus=:'status' msget texts
 'acqmedia' acqset 'Media check: ',('status' msget texts),' - ','message' msget texts
 acqsay 'Media check finished. Nothing was read.'
 acqenable 1
 i.0 0 return.
end.
acqsaved=:(0<#&>s)#s=.<;._2 (('saved_projects' msget texts),LF)
acqproject=:'project' msget texts
acqrepo=:'repository' msget texts
acqreponame=:'repository_name' msget texts
acqassociated=:(,'1')-:,'associated' msget texts
acqnextkey=:'next_key' msget texts
acqnexttext=:'next_text' msget texts
acqplanstatus=:'plan_status' msget texts
acqrec=:'recommended' msget texts
acqsrc=:qlines
acqinfo=:ulines
acqtexts=:texts
if. op-:'acq_run' do.
 acqsummary=:'summary' msget texts
 if. #'blocked_text' msget texts do.
  acqsummary=:'NOT STARTED: ','blocked_text' msget texts
  'acqprog' acqsetm 'Nothing was read or copied.'
 else.
  'acqprog' acqsetm 'Finished: ','run_state' msget texts
 end.
elseif. (<op) e. 'acq_plan';'acq_project';'acq_associate' do.
 NB. the summary of an earlier run belongs to the previous plan
 acqsummary=:''
end.
acqshow''
acqsay 'message' msget texts
if. -.dcquiet do.
 if. (<op) e. 'acq_project';'acq_associate';'acq_plan';'acq_run';'acq_defer' do. dcnotify 'acq' end.
end.
dcquiet=:0
i.0 0
)

NB. ---- events -----------------------------------------------------------------------------------------------------------------
acq_acqproject_select=:3 :0
name=.acqget 'acqproject'
if. (0=#name)+.name-:acqproject do. i.0 0 return. end.
acqsay 'Opening project "',name,'"'
'project' acqrequest ,<'project';name
)
acq_acqsources_select=:3 :0
acqdetailshow''
acqenable -.busy
i.0 0
)
acq_acqdrive_select=:3 :0
'acqmedia' acqset 'Media check: not done yet for this drive.'
acqmediastatus=:''
acqenable -.busy
i.0 0
)
acq_acqcons_button=:3 :0
cslopen''
)
acq_acqrepobtn_button=:3 :0
repopenwindow''
)
acq_acqassoc_button=:3 :0
if. (0=#acqproject)+.0=#acqrepo do. acqsay 'Choose a project and open a repository first.' return. end.
acqsay 'Associating the project with the repository: no drive is read, nothing is copied'
'associate' acqrequest 0$a:
)
acq_acqplanbtn_button=:3 :0
acqsay 'Calculating source priorities in J from the repository columns; no drive is read'
'plan' acqrequest 0$a:
)
acq_acqnextbtn_button=:3 :0
select. acqnextkey
case. 'project' do. acqcons_button''
case. 'repository' do. acq_acqrepobtn_button''
case. 'associate' do. acq_acqassoc_button''
case. 'plan' do. acq_acqplanbtn_button''
case. 'acquire' do. acq_acqrun_button''
case. 'attention' do. acqsay 'Select the source that needs attention and use Retry failed (or Defer failures).'
end.
i.0 0
)
acqcons_button=:acq_acqcons_button
acq_acqrefreshdrives_button=:3 :0
acqsay 'Listing connected drives (names, types and file systems only)'
'drives' acqrequest 0$a:
)
acq_acqcheck_button=:3 :0
q=.acqselected ''
root=.acqdriveroot ''
if. (0=#q)+.0=#root do. acqsay 'Select a source and a drive first.' return. end.
acqsay 'Checking the medium (identity evidence only; no file is read)'
'check' acqrequest (<'source';q),<'drive';root
)
acqrunwith=:3 :0
NB. y: retry level 0 normal, 1 failed, 2 failed and deferred
q=.acqselected ''
root=.acqdriveroot ''
if. (0=#q)+.0=#root do. acqsay 'Select a source and a drive first. Use Refresh drives to list them.' return. end.
if. -.acqplanstatus-:'current' do. acqsay 'The priorities are out of date. Recalculate them first.' return. end.
conf=.acqchecked 'acqconfirm'
part=.acqchecked 'acqpartial'
acqrunning=:1
acqsummary=:''
'acqprog' acqsetm 'Starting. Reading is verified file by file; Cancel stops safely.'
acqsay 'Acquiring: sources and media are only read, never changed'
'run' acqrequest (<'source';q),(<'drive';root),(<'confirmed';":conf),(<'retry';":y),(<'partial';":part),<'changed';'0'
)
acq_acqrun_button=:3 :0
acqrunwith 0
)
acq_acqretry_button=:3 :0
acqrunwith 1
)
acq_acqretryall_button=:3 :0
acqrunwith 2
)
acq_acqdefer_button=:3 :0
q=.acqselected ''
if. 0=#q do. return. end.
acqsay 'Setting aside the failures of this source'
'defer' acqrequest ,<'source';q
)

NB. ---- cross-window refresh ---------------------------------------------------------------------------------------------------
NB. A change made in one window (project created/opened/changed, repository created/opened/associated, catalogues added or removed, a
NB. decision changed, a plan recalculated, an acquisition finished) must be visible in the others. dcnotify records which windows need
NB. an INEXPENSIVE state refresh; dcrefreshrun performs one per idle tick. Nothing here starts an inventory recalculation: the
NB. Consolidation preview is only marked out of date by its own logic and recalculated by its own button.
dcnotify=:3 :0
if. y-:'catsel' do.
 NB. catalogues were registered, removed or re-chosen: only the Discovery window shows that
 if. discwin'' do. dcwant=:~. dcwant,<'disc' end.
 i.0 0 return.
end.
want=.0$a:
if. -.y-:'acq' do. if. acqwin '' do. want=.want,<'acq' end. end.
if. -.y-:'repo' do. if. repwin '' do. want=.want,<'repo' end. end.
if. -.y-:'consol' do. if. wdisparent 'consol' do. want=.want,<'consol' end. end.
dcwant=:~. dcwant,want
i.0 0
)
dcrefreshrun=:3 :0
if. (0=#dcwant)+.busy do. i.0 0 return. end.
w=.>{.dcwant
dcwant=:}.dcwant
select. w
case. 'disc' do.
 discquiet=:1
 'catalogues' discrequest 0$a:
case. 'acq' do. 'state' acqquiet 0$a:
case. 'repo' do.
 dcquiet=:1
 'state' reprequest 0$a:
case. 'consol' do.
 if. (acqproject-:cslproj)+.0=#acqproject do. else.
  dcquiet=:1
  cslrequestprojects''
 end.
end.
i.0 0
)
