#!/usr/bin/env python
#
# Copyright (c) 2020, The Linux Foundation. All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are
# met:
#     * Redistributions of source code must retain the above copyright
#       notice, this list of conditions and the following disclaimer.
#     * Redistributions in binary form must reproduce the above
#       copyright notice, this list of conditions and the following
#       disclaimer in the documentation and/or other materials provided
#       with the distribution.
#     * Neither the name of The Linux Foundation nor the names of its
#       contributors may be used to endorse or promote products derived
#       from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED "AS IS" AND ANY EXPRESS OR IMPLIED
# WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF
# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NON-INFRINGEMENT
# ARE DISCLAIMED.  IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS
# BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR
# BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
# WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE
# OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN
# IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
# This script will help to create update-alternatives files
# for all QC packages automaticlly.
#
# OE packages information:
#     dic1 = { runtime_pkg:[recipe_pkg bb_name /file1_path /file2_path ...], ... }
# OSS package information which just contains conflict file:
#     dic2 = { runtime_pkg:[oss_pkg: /file1_path /file2_path ...], ... }
# OSS package information which contains conlict file's correspoding package's all files 
#     dic3 = { oss_pkg:[/file1_path /file2_path ...], ... }
# OSS package information which contains conlict pkg's all files, now runtime_pkg = oss_pkg. 
#     dic4 = { oss_pkg:[/file1_path /file2_path ...], ... }

from ntpath import join
import sys, os
import shutil
import time
import urllib3
import argparse
import requests
import re
from threading import Thread, Lock
from time import ctime
parser = argparse.ArgumentParser(description='create update-alternatives files')
parser.add_argument('--pkg', type=str, default = None, help='input pkg name which defined in your bb file')
args = parser.parse_args()

# Get the MACHINE
if os.path.exists('./conf/auto.conf'):
    with open('./conf/auto.conf') as f:
        # Read the entire file
        content = f.read()
        # Use a regular expression to match the value of MACHINE
        match = re.search(r'MACHINE\s*\?=\s*"([^"]*)"', content)
        if match:
            machine = match.group(1)
            # Replace the "-" symbol in the string with "_"
            machine = machine.replace("-", "_")
            print("MACHINE = %s" %machine)
else:
    print("Error: conf/auto.conf do not exit!\nPlease run: bitbake qti-ubuntu-robotics-image")
    exit()

status_path = "./tmp-glibc/work/%s-oe-linux/qti-ubuntu-robotics-image/1.0-r0/rootfs/var/lib/dpkg/status" %machine
rootfs_path = "./tmp-glibc/work/%s-oe-linux/qti-ubuntu-robotics-image/1.0-r0/rootfs" %machine
status_copy = "./update-alternatives/config/status"
inc_files_location = "./update-alternatives/config/inc/"
rm_files_location = "./update-alternatives/config/rm/"
bbappend_files_location = "./update-alternatives/config/bbappend/"
util_location_word = "compatible with."
mechanism_name = "update-alternatives-ubuntu_v2"
version = "focal"
lock = Lock()

pkg_dict=[] # full: (runtime_pkg: recipe_space_pkg)
def get_translate_dict_with_util():
    global pkg_dict
    util_list_pkgs = os.popen("oe-pkgdata-util list-pkgs").read()
    if util_location_word in util_list_pkgs:
        recipe_space_pkgs = util_list_pkgs[util_list_pkgs.rfind(util_location_word)+len(util_location_word)+1:-1].split('\n')
    else:
        recipe_space_pkgs = util_list_pkgs.split('\n')[:-1]
    # print("recipe_space_pkgs= %s" %recipe_space_pkgs)

    util_lookup_pkg = os.popen("oe-pkgdata-util lookup-pkg %s" %(" ".join(recipe_space_pkgs))).read()
    if util_location_word in util_lookup_pkg:
        runtime_pkgs = util_lookup_pkg[util_lookup_pkg.rfind(util_location_word)+len(util_location_word)+1:-1].split('\n')
    else:
        runtime_pkgs = util_lookup_pkg.split('\n')[:-1]
    # print("runtime_pkgs= %s" %runtime_pkgs)

    pkg_dict = dict(list(zip(runtime_pkgs, recipe_space_pkgs)))
    # print("pkg_dict= %s" %pkg_dict)


oe_runtime_pkgs = [] # installed: (runtime_pkg, recipe)
def get_oepkg_from_status(filename):
    if not os.path.exists(filename):
        print("Error: %s do not exit!\nPlease run: bitbake qti-ubuntu-focal-robotics-image" % filename)
        exit()
    else:
        shutil.copyfile(filename,status_copy)
    f = open(filename, 'r')
    pkgs_info = f.read()
    prefix_len_Package = len("Package: ")
    prefix_len_OE = len("OE: ")
    for pkg_info in pkgs_info.split('\n\n'):
        if "OE:" in pkg_info:
            recipe_info = pkg_info[pkg_info.find("OE: "):]
            oe_runtime_pkgs.append((pkg_info[prefix_len_Package:pkg_info.find('\n')],recipe_info[prefix_len_OE:recipe_info.find('\n')]))
    # print("oe_runtime_pkgs= %s" %oe_runtime_pkgs)

oe_recipe_space_pkgs = dict() # installed: (recipe_space_pkg: recipe)
oe_pkg_files = dict() # installed: (recipe_space_pkg, files)
def get_files_from_oepkg():
    global oe_recipe_space_pkgs
    global oe_pkg_files
    # for oe_runtime_pkg,recipe in oe_runtime_pkgs:
    for oe_runtime_pkg,recipe in oe_runtime_pkgs:
        if oe_runtime_pkg in pkg_dict:
            oe_recipe_space_pkgs[pkg_dict[oe_runtime_pkg]] = recipe

    util_list_pkg_files = os.popen("oe-pkgdata-util list-pkg-files %s" %(" ".join(list(oe_recipe_space_pkgs.keys())))).read()
    if util_location_word in util_list_pkg_files:
        pkg_files = util_list_pkg_files[util_list_pkg_files.rfind(util_location_word)+len(util_location_word)+1:-1].split('\n')
    else:
        pkg_files = util_list_pkg_files.split('\n')[:-1]

    temp_files = ""
    temp_pkg = pkg_files[0]
    for item in pkg_files:
        if "RPROVIDES" in item:
            continue
        if ":" in item:
            oe_pkg_files[temp_pkg[:-1]] = temp_files
            temp_pkg = item
            temp_files = ""
        elif "\t" in item:
            temp_files = item[1:] + " " + temp_files
    del oe_pkg_files['msm-header']
    del oe_pkg_files['libpython3']
    # print("oe_pkg_files= %s" %oe_pkg_files)

conflict_files = [] #conflict_files
qcom_specific_files = [] #qcom_specific_files
conflict_files_dict = dict() #installed: (recipe_space_pkg, conflict_files)
def apt_file_filter(file_location):
    global conflict_files
    global qcom_specific_files
    global lock
    # file_location is from the actual packages
    ele = file_location[file_location.rfind('/')+1:]

    if file_location == "":
        return
    if "/opt/qti/" in file_location or ".debug" in file_location:
        return
    if os.path.islink(rootfs_path + file_location):
        if "/etc/alternatives" in os.readlink(rootfs_path + file_location) or "/opt/qti/" in os.readlink(rootfs_path + file_location):
            print("Had configured for %s" %file_location)
            return
    try:
        html = requests.get("https://packages.ubuntu.com/search?suite=%s&arch=arm64&searchon=contents&keywords=%s" %(version,ele),verify=False).text
    except requests.exceptions.RequestException as e:
        print("Some Ambiguous Exception:", e)
    except requests.exceptions.ConnectionError as ece:
        print("Connection Error:", ece)
    except requests.exceptions.Timeout as et:
        print("Timeout Error:", et)

    if "Sorry, your search gave no results" in html:
        # print("Can't find in any Ubuntu package: %s" %file_location)
        return
    else:
        files_maybe = re.findall('\"file\">(.*?)<', html) # files_maybe is from the ubuntu(aarch64-linux-gnu)
        if file_location[:file_location.rfind('/')+1] in files_maybe: #totally match
            lock.acquire()
            conflict_files.append(file_location)
            print("Totally match, need to alternative for %s" %file_location)
            lock.release()
            return
        for file_maybe in files_maybe:
            file_maybe_split = file_maybe[1:].split("/")
            file_location_split = file_location[1:file_location.rfind('/')].split("/")
            diff1 = set(file_maybe_split).difference(set(file_location_split))
            # diff2 = set(file_location_split).difference(set(file_maybe_split))
            # if "".join(diff1) == "aarch64-linux-gnu" and "".join(diff2) == "":
            if "".join(diff1) == "aarch64-linux-gnu":
                lock.acquire()
                conflict_files.append(file_maybe + ele)
                qcom_specific_files.append(file_location)
                print("%s need to alternative for %s" %(file_maybe + ele,file_location))
                print("qcom_specific file need to alternative for %s" %(file_location))
                lock.release()

def fitler_pkg_files():
    global conflict_files_dict
    global conflict_files
    for item in oe_pkg_files.items():
        conflict_files = []
        threads = []
        for file_location in item[1][:-1].split(" "):
            t1 = Thread(target=apt_file_filter, args=(file_location,))
            threads.append(t1)
            t1.start()
        for t in threads:
            t.join()
        conflict_files_dict[item[0]] = conflict_files

def feed_ua_configuration():
    conflict_flag = 0
    qcom_specific = " ".join(qcom_specific_files)
    for item in conflict_files_dict.items():
        if not item[1]:
            continue
        else:
            conflict_flag = 1
            output_inc = inc_files_location + oe_recipe_space_pkgs[item[0]] + ".inc"
            output_bbappend = bbappend_files_location + oe_recipe_space_pkgs[item[0]] + "_%.bbappend"
            f2 = open(output_bbappend, 'w+')
            if not os.path.getsize(output_bbappend):
                f2.write("# config update-alternatives for %s\n" %oe_recipe_space_pkgs[item[0]])
                f2.write("require  update-alternatives/%s" %oe_recipe_space_pkgs[item[0]] + ".inc")
            f2.close()
            f1 = open(output_inc, 'a+')
            if not os.path.getsize(output_inc):
                f1.write("# use update-alternatives mechanism\n")
                f1.write("inherit %s\n" %mechanism_name)
            f1.write("\n")
            f1.write("# set update-alternatives priority for \"%s\" package\n" %item[0])
            f1.write("ALTERNATIVE_PRIORITY_%s = \"100\"\n" %item[0])
            f1.write("\n")
            file_list = ""
            for file_config in item[1]:
                file_list = file_list + " " + file_config[file_config.rfind('/')+1:]
            f1.write("# set update-alternatives register name for \"%s\" package\n" %item[0])
            f1.write("ALTERNATIVE_%s = \"%s\"\n" %(item[0], " ".join(set(file_list.split(" ")))))
            f1.write("\n")
            f1.write("# set update-alternatives symbolic link path or real target path for \"%s\" package\n" %item[0])
            file_list = ""
            for ua_file in item[1]:
                if ua_file in qcom_specific:
                    f1.write("QTI_SEPECIFIC_LINK[%s] = \"%s\"\n" %(ua_file[ua_file.rfind('/')+1:], ua_file))
                    file_list = file_list + " " + ua_file
                    continue
                if not ua_file[ua_file.rfind('/')+1:] in file_list:
                    file_list = file_list + " " + ua_file
                f1.write("ALTERNATIVE_LINK_NAME[%s] = \"%s\"\n" %(ua_file[ua_file.rfind('/')+1:], ua_file))
                f1.write("\n")
            f1.write("# set FILES for \"%s\" package\n" %item[0])
            f1.write("FILES_%s += \"%s\"\n" %(item[0],file_list))
            f1.write("\n")
            f1.close()
    if not conflict_flag:
        print("\n")
        print("----------------------------------------------------\n")
        print("-------- Pass checking, Not Conflict here :) -------\n")
        print("----------------------------------------------------\n")
    else:
        print("\n")
        print("-------------------------------------------------- ------------\n")
        print(" Finish checking, output is in \"update-alternatives/config/\" \n")
        print("-------------------------------------------------- ------------\n")

def feed_rm_configuration():
    conflict_files_list = list(conflict_files_dict.values())
    qcom_specific = " ".join(qcom_specific_files)
    while [] in conflict_files_list:
        conflict_files_list.remove([])
    f4 = open(rm_files_location + "conflict_files.list", 'w+')
    f4.write("# Confilct files will be removed in rootfs at do_rootfs.\n")
    f4.write("CONFLICT_FILES += \"  \\\n")
    for item_files in conflict_files_list:
        for item_file in item_files:
            if not item_file in qcom_specific:
                f4.write("                  %s  \\\n" %item_file)
    f4.write("                  \"\n")
    f4.close()

def create_prop_folder():
    if os.path.lexists("update-alternatives/config/bbappend"):
        shutil.rmtree("update-alternatives/config/bbappend")
    if os.path.lexists("update-alternatives/config/inc"):
        shutil.rmtree("update-alternatives/config/inc")
    if os.path.lexists("update-alternatives/config/rm"):
        shutil.rmtree("update-alternatives/config/rm")
    os.makedirs("update-alternatives/config/bbappend")
    os.makedirs("update-alternatives/config/inc")
    os.makedirs("update-alternatives/config/rm")

if __name__ == '__main__':
    # start = time()
    urllib3.disable_warnings()
    create_prop_folder()
    get_translate_dict_with_util()
    get_oepkg_from_status(status_path)
    get_files_from_oepkg()
    fitler_pkg_files()
    feed_ua_configuration()

    # feed_rm_configuration()

