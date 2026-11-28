NB. Bootstrap a private installed-library profile. -js stays ASCII even when
NB. the runtime directory contains Unicode; Windows J argv filenames do not.
3 :0 ''
sentence=.>{:ARGV_z_
worker=.a.{~0".9}.sentence
directory=.(worker i:'/'){.worker
0!:0 <directory,'/runtime-profile.ijs'
)
