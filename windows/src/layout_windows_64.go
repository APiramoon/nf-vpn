//go:build windows && (amd64 || arm64)

package main

// INTERNET_PER_CONN_OPTIONW / INTERNET_PER_CONN_OPTION_LISTW on 64-bit Windows
type perConnOpt struct {
	Option uint32
	_      uint32
	Value  uintptr
}

type perConnList struct {
	Size  uint32
	_     uint32
	Conn  uintptr
	Count uint32
	Err   uint32
	Opts  uintptr
}

const jobInfoSize = 144 // JOBOBJECT_EXTENDED_LIMIT_INFORMATION
