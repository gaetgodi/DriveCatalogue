NB. Native Windows JQt entry point. Load this script in the installed JQt runtime.
NB. Python remains a separate acquisition/registry helper, never the GUI launcher.
NB. Personal startup and explicit load can both name this entry. Keep one GUI.
3 :0 ''
if. IFQT do.
 if. wdisparent 'catalogue' do. return. end.
end.
drive_catalogue_entry_z_=:0
drive_catalogue_file_z_=: > (4!:4 <'drive_catalogue_entry_z_'){4!:3''
APPROOT_z_=: }: >0{fpathname drive_catalogue_file_z_ rplc '\';'/'
load APPROOT,'/catalogue_native.ijs'
entry_cataloguenative_''
)
