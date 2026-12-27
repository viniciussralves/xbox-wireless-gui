# COPR build helper: `srpm` target packs the current checkout.
# https://docs.pagure.org/copr.copr/user_documentation.html#make-srpm
NAME := xbox-wireless-gui
# caminhos a partir da raiz: serve a `make -C .copr` e `make -f .copr/Makefile`
ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))..)
SPEC := $(ROOT)/fedora/$(NAME).spec
# o COPR passa `outdir`; o uso manual, `OUTDIR`
OUTDIR ?= $(outdir)
VERSION := $(shell awk '/^Version:/{print $$2; exit}' $(SPEC))
TARBALL := $(NAME)-$(VERSION).tar.gz

srpm:
	mkdir -p $(OUTDIR)
	rm -rf /tmp/copr-xwg && mkdir -p /tmp/copr-xwg
	git -C $(ROOT) archive --format=tar.gz --prefix=$(NAME)-$(VERSION)/ \
		-o /tmp/copr-xwg/$(TARBALL) HEAD
	cp /tmp/copr-xwg/$(TARBALL) $(OUTDIR)/
	rpmbuild -bs --define "_sourcedir $(OUTDIR)" \
		--define "_srcrpmdir $(OUTDIR)" $(SPEC)
