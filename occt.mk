# The version of OCCT and the commands that build it. The CI builds OCCT again when this file or a
# patch in patches/occt changes: keep everything else in the Makefile.

.PHONY: download-occt
download-occt:
	@if [ -d vendors/occt/.git ]; then \
		if [ "$$(git -C vendors/occt rev-parse HEAD)" != "$$(git -C vendors/occt rev-parse 'refs/tags/V8_0_1^{}' 2>/dev/null)" ]; then \
			echo "vendors/occt is not checked out at OCCT V8_0_1; leaving it unchanged" >&2; \
			exit 1; \
		fi; \
		echo "OCCT V8_0_1 Git checkout already exists; archive SHA-256 verification was not performed"; \
	elif [ -f vendors/occt/.occt-archive-sha256 ] && \
		[ "$$(cat vendors/occt/.occt-archive-sha256)" = "0d6913eae4bcc09a3653ceced6dda1aec11c35a1513d4c06762c9b002092c68a" ]; then \
		echo "OCCT V8_0_1 was previously extracted from the SHA-256-verified archive"; \
	elif [ -e vendors/occt ]; then \
		echo "vendors/occt already exists; leaving it unchanged" >&2; \
		exit 1; \
	else \
		set -eu; \
		mkdir -p vendors; \
		tmp=$$(mktemp -d vendors/.occt-download.XXXXXX); \
		trap 'rm -rf "$$tmp"' EXIT HUP INT TERM; \
		curl -fL --retry 3 -o "$$tmp/occt.tar.gz" https://codeload.github.com/Open-Cascade-SAS/OCCT/tar.gz/refs/tags/V8_0_1; \
		echo "0d6913eae4bcc09a3653ceced6dda1aec11c35a1513d4c06762c9b002092c68a  $$tmp/occt.tar.gz" | sha256sum -c -; \
		mkdir "$$tmp/source"; \
		tar -xzf "$$tmp/occt.tar.gz" --strip-components=1 -C "$$tmp/source"; \
		echo "0d6913eae4bcc09a3653ceced6dda1aec11c35a1513d4c06762c9b002092c68a" > "$$tmp/source/.occt-archive-sha256"; \
		mv "$$tmp/source" vendors/occt; \
	fi

.PHONY: patch-occt
patch-occt: download-occt
	@set -eu; \
	for file in patches/occt/*.patch; do \
		if patch -d vendors/occt -p1 -R -f -s --dry-run < "$$file" > /dev/null 2>&1; then \
			echo "$$file is already applied"; \
		else \
			patch -d vendors/occt -p1 -N -r - < "$$file"; \
		fi; \
	done

OCCT_BUILD_JOBS ?= 4
OCCT_INSTALL_PREFIX ?= $(CURDIR)/vendors/occt-egl-install
OCCT_INSTALL_RPATH ?= $$ORIGIN;$$ORIGIN/../lib

.PHONY: build-occt
build-occt: patch-occt
	cmake -S vendors/occt -B build/occt-egl -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_RPATH='$(OCCT_INSTALL_RPATH)' $(OCCT_CMAKE_ARGS) -DUSE_XLIB=OFF -DCMAKE_INSTALL_PREFIX="$(OCCT_INSTALL_PREFIX)"
	cmake --build build/occt-egl --config Release --parallel $(OCCT_BUILD_JOBS)

.PHONY: install-occt
install-occt: build-occt
	cmake --install build/occt-egl --config Release

# The options of the CI, for example `make install-occt OCCT_CMAKE_ARGS='$(OCCT_CI_OPTIONS)'`.
# Draw is OCCT's test program. It needs Tcl and Tk, and the extensions do not use it.
OCCT_CI_OPTIONS = -G Ninja -DBUILD_MODULE_Draw=OFF
# A wheel must not need FreeType, Fontconfig, and Expat: OCCT uses them only to draw text.
OCCT_WHEEL_OPTIONS = $(OCCT_CI_OPTIONS) -DUSE_FREETYPE=OFF
