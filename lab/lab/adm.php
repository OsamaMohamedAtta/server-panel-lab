<?php
$u=App\Models\User::where('name','admin')->first();
$f=trim(file_get_contents(storage_path('app/private/initial-admin-password')));
echo "lab_pw=".var_export(Hash::check(getenv('LABPW'),$u->password),true)." file_pw=".var_export(Hash::check($f,$u->password),true)." admin=".var_export(Hash::check('admin',$u->password),true)." must=".var_export($u->must_change_password,true)." updated=".$u->updated_at."\n";
