NB. Stage 7 private profile. Never load an installed profilex or personal startup.
3 :0 ''
jpathsep_z_=: '/'&(('\' I.@:= ])})
root=.a.{~0".2!:5 'DRIVE_CATALOGUE_BOOT_ROOT_BYTES'
state=.a.{~0".2!:5 'DRIVE_CATALOGUE_BOOT_STATE_BYTES'
session=.a.{~0".2!:5 'DRIVE_CATALOGUE_BOOT_SESSION_BYTES'
ids=.;:'addons bin break config home install snap system tools temp user'
values=.(root,'/addons');(root,'/bin');(state,'/j-user/break');(state,'/j-user/config');state;root;(state,'/j-user/snap');(root,'/system');(root,'/tools');(session,'/temp');(state,'/j-user')
SystemFolders_j_=:ids,.values
system=.root,'/system'
0!:0 <session,'/boot.ijs'
)
