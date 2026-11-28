NB. DC6C Repository window and About window.
NB. The Repository window (opened from the Consolidation window) creates, opens and inspects the permanent historical consolidation repository,
NB. shows its location, identity, schema version, capacity and statistics (kept apart: selected occurrences, potential duplicate content that is
NB. only a metadata candidate, verified preserved content and content that still needs acquisition), associates a saved DC6B consolidation project
NB. with it (no historical drive is read, nothing is copied) and opens the repository folder in Windows Explorer. All work happens in the browse
NB. helper (catalogue_repository*.py); this file only shows results and sends the owner's choices.
NB. The About window shows the application version, build identity and abbreviated Git commit (catalogue_build.py).
cocurrent 'catalogueapp'
repwaiting=:0
reppending=:''
repopenflag=:0
repinfolines=:0$a:
repprojlines=:0$a:
repsaved=:0$a:
repbuild=:''
repopenproject=:''
repmessage=:''
aboutlines=:0$a:

REPOFORM=:0 :0
pc repo;pn "Drive Catalogue — Repository";
bin v;
cc rephelp static;cn "The repository is one ordinary folder of preserved files plus a metadata database. It can be copied to another drive and opened there. Nothing is copied from any historical drive here.";
bin h;cc replocationlabel static;cn "Repository folder";cc replocation edit;set replocation sizepolicy expanding fixed;cc repbrowse button;cn "Browse...";bin z;
bin h;cc repnamelabel static;cn "Name (new repository)";cc repname edit;set repname sizepolicy expanding fixed;cc repallow checkbox;cn "Allow a location inside a catalogued source";bin z;
bin h;cc repcreate button;cn "Create repository";cc repopen button;cn "Open repository";cc repfolder button;cn "Open repository folder";cc reprefresh button;cn "Refresh";cc repwork button;cn "Workspace...";bin s;cc rephelpbtn button;cn "Help (F1)";cc repclose button;cn "Close";bin z;
cc repinfolabel static;cn "Repository location, identity, schema, capacity and content";
minwh 880 270;cc repinfo editm readonly;set repinfo sizepolicy expanding expanding;
cc repprojlabel static;cn "Associated consolidation projects";
minwh 880 90;cc repprojects editm readonly;
bin h;cc repassoclabel static;cn "Consolidation project";cc repproject combobox;set repproject sizepolicy expanding fixed;cc repassoc button;cn "Associate project with repository";cc repcancel button;cn "Cancel";bin z;
cc repbuildline static;
cc repstatus static;cn "Reading the repository state";
bin z;
)

ABOUTFORM=:0 :0
pc about;pn "About Drive Catalogue";
bin v;
minwh 560 190;cc aboutinfo editm readonly;
bin h;bin s;cc aboutclose button;cn "Close";bin z;
bin z;
)

NB. ---- helpers ----------------------------------------------------------------------------------------------------------------
repwin=:3 :0
repopenflag*.wdisparent 'repo'
)
repsay=:3 :0
repmessage=:y
if. repwin '' do.
 wd 'psel repo'
 wd 'set repstatus text *',display y
 wd 'psel catalogue'
end.
i.0 0
)
repprogress=:3 :0
if. repwaiting do. repsay y end.
i.0 0
)
repworkcontrols=:3 :0
if. repwin '' do.
 wd 'psel repo'
 for_c.;:'replocation repbrowse repname repallow repcreate repopen repfolder reprefresh repproject repassoc repinfo repprojects' do. wd 'set ',(>c),' enable ',":y end.
 wd 'set repcancel enable ',":-.y
 wd 'psel catalogue'
end.
i.0 0
)
repget=:3 :0
wd 'psel repo'
r=.dtb dltb wd 'get ',y,' text'
wd 'psel catalogue'
r
)
repjoin=:3 :0
t=.utf8 ; (display each y),each LF
' ' (I.t e.(0 1 9 13 127){a.)}t
)
repfill=:4 :0
NB. x: control, y: boxed list of lines -> list box items (the control must be selected already)
if. 0=#y do. wd 'set ',x,' items' else. wd 'set ',x,' items ',; (DEL,each display each y),each DEL end.
i.0 0
)
reprequest=:4 :0
NB. x: operation name (repo_<x> on the helper); y: boxed key;value pairs
if. busy do. i.0 0 return. end.
reppending=:'repo_',x
invpending=:'repo_',x
repwaiting=:1
'inv' request (<'op';'repo_',x),y
)

NB. ---- window -----------------------------------------------------------------------------------------------------------------
repopenwindow=:3 :0
if. busy do. i.0 0 return. end.
if. repwin '' do. wd 'psel repo;pshow;ptop' else.
 wd REPOFORM
 repopenflag=:1
 wd 'psel repo'
 wd 'set repcancel enable 0'
 wd 'pshow'
 wd 'psel catalogue'
end.
'state' reprequest 0$a:
)
repclosewindow=:3 :0
if. repwin '' do. wd 'psel repo;pclose' end.
repopenflag=:0
wd 'psel catalogue'
i.0 0
)
repshow=:3 :0
if. -.repwin '' do. i.0 0 return. end.
wd 'psel repo'
NB. read-only statistics are plain text (a list box would show a selection highlight that selects nothing)
wd 'set repinfo text *',repjoin repinfolines
wd 'set repprojects text *',repjoin repprojlines
'repproject' repfill repsaved
if. #repsaved do.
 ix=.repsaved i. <repopenproject
 if. ix=#repsaved do. ix=.0 end.
 wd 'set repproject select ',":ix
end.
wd 'set repbuildline text *',display 'Build: ',repbuild
wd 'psel catalogue'
i.0 0
)

NB. ---- replies ----------------------------------------------------------------------------------------------------------------
repfail=:3 :0
repwaiting=:0
repsay 'Stopped: ',400{.y
i.0 0
)
reporeply=:3 :0
'texts nums rows ulines qlines'=.y
repwaiting=:0
if. 'repo_build'-:reppending do.
 aboutlines=:<;._2 (('text' msget texts),LF)
 aboutshowwindow''
 i.0 0 return.
end.
repbuild=:'build' msget texts
repopenproject=:'open_project' msget texts
s=.<;._2 (('saved_projects' msget texts),LF)
repsaved=:(0<#&>s)#s
repinfolines=:0$a:
for_u. ulines do. repinfolines=:repinfolines,<unhex >1{>u end.
repprojlines=:0$a:
for_q. qlines do. repprojlines=:repprojlines,<unhex >2{>q end.
isopen=.'1'-:,'open' msget nums
if. isopen do.
 loc=.'location' msget texts
 if. repwin '' do.
  wd 'psel repo'
  wd 'set replocation text *',display loc
  wd 'psel catalogue'
 end.
elseif. #'remembered' msget texts do.
 if. repwin '' do.
  wd 'psel repo'
  if. 0=#dtb dltb wd 'get replocation text' do. wd 'set replocation text *',display 'remembered' msget texts end.
  wd 'psel catalogue'
 end.
end.
repshow''
repsay 'message' msget texts
if. -.dcquiet do.
 if. (<reppending) e. 'repo_create';'repo_open';'repo_associate' do. dcnotify 'repo' end.
end.
dcquiet=:0
i.0 0
)

NB. ---- events -----------------------------------------------------------------------------------------------------------------
repo_close=:repclosewindow
repo_repclose_button=:repclosewindow
repo_repcancel_button=:3 :0
catalogue_cancel_button''
)
repo_reprefresh_button=:3 :0
'state' reprequest 0$a:
)
repo_repbrowse_button=:3 :0
start=.(repget 'replocation') rplc '"';''
d=.wd 'mb dir "Choose the folder of the repository" "',start,'"'
if. #d do.
 wd 'psel repo'
 wd 'set replocation text *',d
 wd 'psel catalogue'
 if. fexist d,'/REPOSITORY.json' do. 'open' reprequest ,<'location';d end.
end.
i.0 0
)
repo_repcreate_button=:3 :0
loc=.repget 'replocation'
if. 0=#loc do. repsay 'Type or browse to the folder for the new repository.' return. end.
wd 'psel repo'
allow=.0".wd 'get repallow value'
wd 'psel catalogue'
'create' reprequest (<'location';loc),(<'name';repget 'repname'),<'allow';":allow
)
repo_repopen_button=:3 :0
loc=.repget 'replocation'
if. 0=#loc do. repsay 'Type or browse to the folder of the repository to open.' return. end.
'open' reprequest ,<'location';loc
)
repo_repfolder_button=:3 :0
'explorer' reprequest 0$a:
)
repo_repassoc_button=:3 :0
name=.repget 'repproject'
if. 0=#name do. repsay 'There is no saved consolidation project. Create one in the Consolidation window first.' return. end.
repsay 'Associating project "',name,'": reading its catalogues (no drive is read, nothing is copied)'
'associate' reprequest ,<'project';name
)
catalogue_cslrepo_button=:repopenwindow
repo_rephelpbtn_button=:3 :0
helpopen 'REPOSITORY CREATION'
)
repo_repwork_button=:3 :0
acqopenwindow''
)

NB. ---- About ------------------------------------------------------------------------------------------------------------------
catalogue_aboutshow_button=:3 :0
if. busy do. i.0 0 return. end.
reppending=:'repo_build'
invpending=:'repo_build'
'inv' request ,<'op';'build_info'
)
aboutshowwindow=:3 :0
if. -.wdisparent 'about' do. wd ABOUTFORM end.
wd 'psel about'
wd 'set aboutinfo text *',display ; aboutlines ,each LF
wd 'pshow;ptop'
wd 'psel catalogue'
i.0 0
)
about_aboutclose_button=:3 :0
if. wdisparent 'about' do. wd 'psel about;pclose' end.
wd 'psel catalogue'
i.0 0
)
about_close=:about_aboutclose_button
